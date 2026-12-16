import React from "react";
import { Check, Copy, ExternalLink, Loader2, Music } from "lucide-react";
import type { SpotifyStatusResponse } from "../../types";
import type { DeskSurfaceTheme } from "../deskThemes";

interface SpotifySetupCardProps {
  theme: DeskSurfaceTheme;
  status: SpotifyStatusResponse | null;
  redirectUri: string;
  copiedUri: boolean;
  onCopyUri: () => void;
  clientIdInput: string;
  onChangeClientId: (val: string) => void;
  clientSecretInput: string;
  onChangeClientSecret: (val: string) => void;
  showAdvancedSecret: boolean;
  onToggleAdvancedSecret: () => void;
  setupError: string | null;
  authBusy: boolean;
  onSaveAndConnect: (e?: React.FormEvent) => void;
  onResetConfig: () => void;
}

export const SpotifySetupCard: React.FC<SpotifySetupCardProps> = ({
  theme,
  status,
  redirectUri,
  copiedUri,
  onCopyUri,
  clientIdInput,
  onChangeClientId,
  clientSecretInput,
  onChangeClientSecret,
  showAdvancedSecret,
  onToggleAdvancedSecret,
  setupError,
  authBusy,
  onSaveAndConnect,
  onResetConfig,
}) => {
  return (
    <div className="flex-1 min-h-0 overflow-y-auto p-5 flex items-center justify-center">
      <div className="w-full max-w-5xl grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* LEFT: 3-STEP DEVELOPER GUIDE */}
        <section
          className={`lg:col-span-6 ${theme.cardBg} border ${theme.borderCls} rounded-2xl p-6 flex flex-col justify-between gap-4`}
        >
          <div className="space-y-3">
            <div className="flex items-center gap-2.5">
              <span className="p-2.5 rounded-xl bg-emerald-500/15 border border-emerald-500/40 text-emerald-300">
                <Music className="w-6 h-6" />
              </span>
              <div>
                <h2 className={`text-xl font-bold ${theme.textPrimary}`}>Connect Spotify via OAuth</h2>
                <p className={`text-sm ${theme.textMuted}`}>
                  1-minute PKCE setup — keeps playing when you switch Desk, Map, or other tabs
                </p>
              </div>
            </div>

            <ol className={`space-y-3 text-sm pt-2 ${theme.textSecondary}`}>
              <li className="flex gap-3">
                <span className="w-6 h-6 rounded-full bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 font-bold text-xs flex items-center justify-center shrink-0">
                  1
                </span>
                <div>
                  Open the{" "}
                  <a
                    href="https://developer.spotify.com/dashboard"
                    target="_blank"
                    rel="noreferrer"
                    className="text-emerald-400 font-semibold hover:underline inline-flex items-center gap-1"
                  >
                    Spotify Developer Dashboard <ExternalLink className="w-3.5 h-3.5" />
                  </a>{" "}
                  and click <span className={`font-semibold ${theme.textPrimary}`}>Create app</span>.
                </div>
              </li>
              <li className="flex gap-3">
                <span className="w-6 h-6 rounded-full bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 font-bold text-xs flex items-center justify-center shrink-0">
                  2
                </span>
                <div className="space-y-1.5 min-w-0 flex-1">
                  <div>
                    Add this exact <span className={`font-semibold ${theme.textPrimary}`}>Redirect URI</span> (Spotify requires{" "}
                    <code className="text-emerald-300">127.0.0.1</code>) and check{" "}
                    <span className={`font-semibold ${theme.textPrimary}`}>Web API</span>:
                  </div>
                  <div className={`flex items-center gap-2 p-2 rounded-lg border ${theme.subCardBg} ${theme.borderCls}`}>
                    <code className="text-xs text-emerald-300 truncate flex-1 select-all">{redirectUri}</code>
                    <button
                      type="button"
                      onClick={onCopyUri}
                      className={`px-2.5 py-1 rounded border text-xs font-semibold inline-flex items-center gap-1 shrink-0 ${theme.badgeCls}`}
                    >
                      {copiedUri ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                      {copiedUri ? "Copied" : "Copy"}
                    </button>
                  </div>
                </div>
              </li>
              <li className="flex gap-3">
                <span className="w-6 h-6 rounded-full bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 font-bold text-xs flex items-center justify-center shrink-0">
                  3
                </span>
                <div>
                  Copy your <span className={`font-semibold ${theme.textPrimary}`}>Client ID</span> from App Settings, paste it on the right, and click{" "}
                  <span className="text-emerald-300 font-semibold">Connect with Spotify</span>.
                </div>
              </li>
            </ol>
          </div>

          <div className={`text-xs pt-3 border-t ${theme.dividerCls} ${theme.textMuted}`}>
            Tip: Lossless streaming quality is configured inside Spotify Desktop → Settings → Audio Quality and applies automatically when controlling playback here.
          </div>
        </section>

        {/* RIGHT: CREDENTIALS & CONNECT ACTION */}
        <section
          className={`lg:col-span-6 ${theme.cardBg} border ${theme.borderCls} rounded-2xl p-6 flex flex-col justify-between gap-4`}
        >
          <form onSubmit={onSaveAndConnect} className="space-y-4">
            <div className="flex items-center justify-between gap-2">
              <h3 className={`text-lg font-bold ${theme.textPrimary}`}>Spotify App Credentials</h3>
              {status?.configured && (
                <span className="px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-500/15 border border-emerald-500/40 text-emerald-300">
                  Client ID saved ({status.client_id_masked})
                </span>
              )}
            </div>

            <div className="space-y-1.5">
              <label className={`block text-sm font-semibold ${theme.textSecondary}`}>
                Spotify Client ID
              </label>
              <input
                type="text"
                value={clientIdInput}
                onChange={(e) => onChangeClientId(e.target.value)}
                placeholder={
                  status?.configured
                    ? `Saved (${status.client_id_masked}) — leave blank to keep`
                    : "e.g. 8f3a91c2b0e44..."
                }
                className={`w-full px-3.5 py-2.5 rounded-xl border text-base focus:outline-none select-text ${theme.inputBg}`}
              />
            </div>

            <div>
              <button
                type="button"
                onClick={onToggleAdvancedSecret}
                className={`text-xs font-semibold hover:underline ${theme.textMuted}`}
              >
                {showAdvancedSecret ? "Hide optional Client Secret" : "+ Optional Client Secret (not needed for PKCE)"}
              </button>
              {showAdvancedSecret && (
                <div className="mt-2 space-y-1">
                  <input
                    type="password"
                    value={clientSecretInput}
                    onChange={(e) => onChangeClientSecret(e.target.value)}
                    placeholder={status?.has_client_secret ? "Saved — enter new secret to replace" : "Optional Client Secret"}
                    className={`w-full px-3.5 py-2 rounded-xl border text-sm focus:outline-none select-text ${theme.inputBg}`}
                  />
                </div>
              )}
            </div>

            {setupError && (
              <div className="p-3 rounded-xl border border-rose-500/40 bg-rose-500/15 text-rose-200 text-sm">
                {setupError}
              </div>
            )}

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <button
                type="submit"
                disabled={authBusy}
                className="flex-1 inline-flex items-center justify-center gap-2 px-5 py-3 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-extrabold text-base transition disabled:opacity-60"
              >
                {authBusy ? <Loader2 className="w-5 h-5 animate-spin" /> : <Music className="w-5 h-5" />}
                {status?.configured && !clientIdInput.trim() ? "Connect with Spotify" : "Save & Connect with Spotify"}
              </button>
              {status?.configured && (
                <button
                  type="button"
                  onClick={onResetConfig}
                  className={`px-3.5 py-3 rounded-xl border text-sm font-semibold hover:text-rose-300 ${theme.badgeCls}`}
                  title="Clear saved Client ID"
                >
                  Reset
                </button>
              )}
            </div>
          </form>

          <div className={`text-xs ${theme.textMuted}`}>
            Tokens stay stored locally in Credenza SQLite (`stockpicker.db`) and refresh automatically.
          </div>
        </section>
      </div>
    </div>
  );
};
