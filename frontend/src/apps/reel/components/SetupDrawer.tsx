import React, { useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  ExternalLink,
  KeyRound,
  Link2,
  LogOut,
  ShieldCheck,
  Upload,
  X,
} from "lucide-react";
import { reelApi } from "../api";
import { SPONSORBLOCK_COLORS, type ReelStatusResponse } from "../types";

interface Props {
  open: boolean;
  status: ReelStatusResponse | null;
  onClose: () => void;
  onStatusChanged: (next: ReelStatusResponse) => void;
  onSubscriptionsChanged: () => void;
}

const ALL_SB_CATS = Object.keys(SPONSORBLOCK_COLORS);

export const SetupDrawer: React.FC<Props> = ({
  open,
  status,
  onClose,
  onStatusChanged,
  onSubscriptionsChanged,
}) => {
  const [apiKey, setApiKey] = useState("");
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [redirectUri, setRedirectUri] = useState(
    status?.oauth_redirect_uri || "http://localhost:8000/api/reel/oauth/callback"
  );
  const [pasteCodeUrl, setPasteCodeUrl] = useState("");
  const [authUrlPreview, setAuthUrlPreview] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (status?.oauth_redirect_uri) {
      setRedirectUri(status.oauth_redirect_uri);
    }
  }, [status?.oauth_redirect_uri]);

  if (!open) return null;

  const canUseCurrentOrigin =
    typeof window !== "undefined" &&
    (window.location.protocol === "https:" ||
      window.location.hostname === "localhost" ||
      window.location.hostname === "127.0.0.1");
  const currentOriginCallback =
    typeof window !== "undefined" ? `${window.location.origin}/api/reel/oauth/callback` : "";

  const quotaPct = status
    ? Math.min(100, Math.round((status.quota_used_today / Math.max(1, status.quota_daily_limit)) * 100))
    : 0;

  const handleSaveCredentials = async () => {
    setBusy("save");
    setMsg(null);
    try {
      const next = await reelApi.saveSettings({
        api_key: apiKey.trim() || undefined,
        oauth_client_id: clientId.trim() || undefined,
        oauth_client_secret: clientSecret.trim() || undefined,
        oauth_redirect_uri: redirectUri.trim() || undefined,
      });
      setApiKey("");
      setClientId("");
      setClientSecret("");
      onStatusChanged(next);
      setMsg({ kind: "ok", text: "Saved credentials securely to local reel.db." });
    } catch (e) {
      setMsg({ kind: "err", text: e instanceof Error ? e.message : "Failed to save settings." });
    } finally {
      setBusy(null);
    }
  };

  const handleStartOAuth = async () => {
    setBusy("oauth");
    setMsg(null);
    setPasteCodeUrl("");
    try {
      const res = await reelApi.getOAuthUrl(redirectUri.trim() || undefined);
      setAuthUrlPreview(res.auth_url);
      window.open(res.auth_url, "_blank", "noopener,noreferrer");
      setMsg({
        kind: "ok",
        text: "Opened Google login. If you're browsing over LAN (192.168.x.x), copy the redirected localhost URL from the address bar and paste it below.",
      });
    } catch (e) {
      setMsg({ kind: "err", text: e instanceof Error ? e.message : "Could not start OAuth." });
    } finally {
      setBusy(null);
    }
  };

  const handleExchangeCode = async () => {
    if (!pasteCodeUrl.trim()) return;
    setBusy("exchange");
    setMsg(null);
    try {
      const res = await reelApi.exchangeOAuthCode(pasteCodeUrl.trim(), redirectUri.trim() || undefined);
      setPasteCodeUrl("");
      setAuthUrlPreview("");
      onStatusChanged(res.status);
      onSubscriptionsChanged();
      setMsg({
        kind: "ok",
        text: `Connected to ${res.account_title || "Google Account"}!`,
      });
    } catch (e) {
      setMsg({ kind: "err", text: e instanceof Error ? e.message : "Code exchange failed." });
    } finally {
      setBusy(null);
    }
  };

  const handleDisconnect = async () => {
    setBusy("disconnect");
    setMsg(null);
    try {
      const next = await reelApi.disconnectOAuth();
      onStatusChanged(next);
      setMsg({ kind: "ok", text: "Disconnected Google OAuth." });
    } catch (e) {
      setMsg({ kind: "err", text: e instanceof Error ? e.message : "Failed to disconnect." });
    } finally {
      setBusy(null);
    }
  };

  const handleToggleSetting = async (patch: {
    sponsorblock_enabled?: boolean;
    sponsorblock_categories?: string[];
    hide_shorts_default?: boolean;
    include_credenza_channels?: boolean;
  }) => {
    try {
      const next = await reelApi.saveSettings(patch);
      onStatusChanged(next);
    } catch (e) {
      setMsg({ kind: "err", text: e instanceof Error ? e.message : "Failed to update option." });
    }
  };

  const handleCsvFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy("csv");
    setMsg(null);
    try {
      const text = await file.text();
      const res = await reelApi.importCsvChannels(text);
      onSubscriptionsChanged();
      setMsg({
        kind: "ok",
        text: `Imported ${res.imported_count} channels (${res.skipped_count} skipped).`,
      });
    } catch (err) {
      setMsg({ kind: "err", text: err instanceof Error ? err.message : "CSV import failed." });
    } finally {
      setBusy(null);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-xs">
      <div className="w-full max-w-md bg-[#0d1424] border-l border-slate-800 h-full overflow-y-auto p-5 flex flex-col gap-5 shadow-2xl">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-sm font-bold text-slate-100">Reel Setup & Tools</h2>
            <p className="text-[11px] text-slate-400">
              YouTube Data API v3, Read-Write OAuth & playback defaults
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg hover:bg-slate-800 text-slate-400 hover:text-slate-100"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {msg && (
          <div
            className={`rounded-lg border px-3 py-2 text-[11.5px] ${
              msg.kind === "ok"
                ? "bg-emerald-500/10 border-emerald-500/35 text-emerald-200"
                : "bg-rose-500/10 border-rose-500/35 text-rose-200"
            }`}
          >
            {msg.text}
          </div>
        )}

        {/* Quota Meter */}
        {status && (
          <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3 space-y-2">
            <div className="flex items-center justify-between text-[11px]">
              <span className="font-semibold text-slate-300">Daily YouTube API Quota</span>
              <span className="tabular-nums text-slate-400">
                {status.quota_used_today.toLocaleString()} / {status.quota_daily_limit.toLocaleString()} units
              </span>
            </div>
            <div className="h-2 rounded-full bg-slate-900 overflow-hidden">
              <div
                className={`h-full transition-all ${
                  quotaPct > 85 ? "bg-rose-500" : quotaPct > 60 ? "bg-amber-400" : "bg-emerald-400"
                }`}
                style={{ width: `${quotaPct}%` }}
              />
            </div>
            <div className="text-[10.5px] text-slate-500">
              Routine feed sync uses free Atom RSS (0 units) + 1 unit per 50 videos enriched. Search = 100 units.
            </div>
          </div>
        )}

        {/* API Key & OAuth Credentials */}
        <div className="rounded-xl bg-slate-900/70 border border-slate-800 p-3.5 space-y-3">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-200">
            <KeyRound className="w-3.5 h-3.5 text-rose-400" />
            Google Cloud Credentials
          </div>

          <div className="space-y-1">
            <label className="text-[11px] text-slate-400 flex items-center justify-between">
              <span>YouTube Data API v3 Key</span>
              {status?.has_api_key && (
                <span className="text-emerald-400 font-mono text-[10px]">
                  saved ({status.api_key_masked})
                </span>
              )}
            </label>
            <input
              type="text"
              name="reel-yt-api-key"
              autoComplete="off"
              spellCheck={false}
              data-lpignore="true"
              data-1p-ignore="true"
              style={apiKey ? ({ WebkitTextSecurity: "disc" } as React.CSSProperties) : undefined}
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder={status?.has_api_key ? "Paste new key to replace…" : "AIza…"}
              className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-100 placeholder-slate-600 focus:outline-none focus:border-rose-500/60"
            />
          </div>

          <div className="space-y-1">
            <label className="text-[11px] text-slate-400 flex items-center justify-between">
              <span>OAuth Client ID</span>
              {status?.has_oauth_client && (
                <span className="text-emerald-400 font-mono text-[10px]">
                  saved ({status.oauth_client_id_masked})
                </span>
              )}
            </label>
            <input
              type="text"
              name="reel-oauth-client-id"
              autoComplete="off"
              spellCheck={false}
              data-lpignore="true"
              data-1p-ignore="true"
              value={clientId}
              onChange={(e) => setClientId(e.target.value)}
              placeholder={status?.has_oauth_client ? "Replace client ID…" : "12345.apps.googleusercontent.com"}
              className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-100 placeholder-slate-600 focus:outline-none focus:border-rose-500/60"
            />
          </div>

          <div className="space-y-1">
            <label className="text-[11px] text-slate-400">OAuth Client Secret</label>
            <input
              type="text"
              name="reel-oauth-client-secret"
              autoComplete="off"
              spellCheck={false}
              data-lpignore="true"
              data-1p-ignore="true"
              style={clientSecret ? ({ WebkitTextSecurity: "disc" } as React.CSSProperties) : undefined}
              value={clientSecret}
              onChange={(e) => setClientSecret(e.target.value)}
              placeholder={status?.has_oauth_client ? "Replace client secret…" : "GOCSPX-…"}
              className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-100 placeholder-slate-600 focus:outline-none focus:border-rose-500/60"
            />
          </div>

          <div className="space-y-1">
            <label className="text-[11px] text-slate-400 flex items-center justify-between gap-2">
              <span>Authorized Redirect URI</span>
              {canUseCurrentOrigin && redirectUri !== currentOriginCallback && (
                <button
                  type="button"
                  onClick={() => setRedirectUri(currentOriginCallback)}
                  className="text-[10px] font-semibold text-cyan-400 hover:text-cyan-300 underline"
                >
                  Use this URL
                </button>
              )}
            </label>
            <input
              type="text"
              name="reel-oauth-redirect-uri"
              autoComplete="off"
              spellCheck={false}
              value={redirectUri}
              onChange={(e) => setRedirectUri(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-[11px] font-mono text-slate-200 focus:outline-none focus:border-rose-500/60"
            />
            <p className="text-[10px] text-slate-500">
              Add this exact URI in Google Cloud Console → OAuth 2.0 Client (Web application). Scope: <code className="text-slate-400">youtube</code>.
            </p>
          </div>

          <button
            type="button"
            onClick={handleSaveCredentials}
            disabled={busy === "save"}
            className="w-full py-1.5 rounded-lg bg-rose-500 hover:bg-rose-400 disabled:opacity-50 text-slate-950 text-xs font-bold transition"
          >
            {busy === "save" ? "Saving…" : "Save Credentials"}
          </button>
        </div>

        {/* Google OAuth Connection */}
        <div className="rounded-xl bg-slate-900/70 border border-slate-800 p-3.5 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-200">
              <Link2 className="w-3.5 h-3.5 text-cyan-400" />
              Google Account (Read-Write)
            </div>
            {status?.oauth_connected && (
              <span className="inline-flex items-center gap-1 text-[10.5px] font-semibold text-emerald-300">
                <CheckCircle2 className="w-3 h-3" />
                Connected
              </span>
            )}
          </div>

          {status?.oauth_connected ? (
            <div className="space-y-2.5">
              <div className="text-xs text-slate-200">
                {status.oauth_account_title || "YouTube Account"}{" "}
                {status.oauth_account_handle && (
                  <span className="text-slate-400">{status.oauth_account_handle}</span>
                )}
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={async () => {
                    setBusy("sync");
                    try {
                      const res = await reelApi.syncOAuthChannels();
                      onSubscriptionsChanged();
                      setMsg({ kind: "ok", text: `Synced ${res.unique_channels} YouTube subscriptions.` });
                    } catch (e) {
                      setMsg({ kind: "err", text: e instanceof Error ? e.message : "Sync failed." });
                    } finally {
                      setBusy(null);
                    }
                  }}
                  disabled={busy === "sync"}
                  className="flex-1 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/40 text-cyan-200 text-xs font-semibold transition"
                >
                  {busy === "sync" ? "Syncing…" : "Sync Subscriptions"}
                </button>
                <button
                  type="button"
                  onClick={handleDisconnect}
                  disabled={busy === "disconnect"}
                  className="px-3 py-1.5 rounded-lg bg-slate-950 hover:bg-rose-500/15 border border-slate-800 hover:border-rose-500/40 text-slate-300 hover:text-rose-200 text-xs inline-flex items-center gap-1 transition"
                >
                  <LogOut className="w-3 h-3" />
                  Disconnect
                </button>
              </div>
            </div>
          ) : (
            <div className="space-y-2.5">
              <button
                type="button"
                onClick={handleStartOAuth}
                disabled={!status?.has_oauth_client || busy === "oauth"}
                className="w-full py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 disabled:opacity-40 text-slate-950 text-xs font-bold inline-flex items-center justify-center gap-1.5 transition"
              >
                <ExternalLink className="w-3.5 h-3.5" />
                Connect Google Account
              </button>

              {authUrlPreview && (
                <a
                  href={authUrlPreview}
                  target="_blank"
                  rel="noreferrer"
                  className="block text-[10.5px] text-cyan-400 hover:underline truncate"
                >
                  Re-open Google login link
                </a>
              )}

              <div className="space-y-1.5 pt-1 border-t border-slate-800/80">
                <label className="text-[10.5px] text-slate-400 block">
                  LAN fallback — paste redirected <code className="text-slate-300">http://localhost:8000/...?code=…</code> URL or code:
                </label>
                <div className="flex gap-1.5">
                  <input
                    type="text"
                    value={pasteCodeUrl}
                    onChange={(e) => setPasteCodeUrl(e.target.value)}
                    placeholder="Paste redirect URL or code…"
                    className="flex-1 min-w-0 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-[11px] text-slate-100 placeholder-slate-600 focus:outline-none focus:border-cyan-500/60"
                  />
                  <button
                    type="button"
                    onClick={handleExchangeCode}
                    disabled={!pasteCodeUrl.trim() || busy === "exchange"}
                    className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-40 text-xs font-semibold text-slate-100"
                  >
                    Link
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* SponsorBlock & Feed Defaults */}
        {status && (
          <div className="rounded-xl bg-slate-900/70 border border-slate-800 p-3.5 space-y-3">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-200">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
              Playback & Feed Defaults
            </div>

            <label className="flex items-center justify-between text-xs text-slate-200 cursor-pointer">
              <span>SponsorBlock auto-skip</span>
              <input
                type="checkbox"
                checked={status.sponsorblock_enabled}
                onChange={(e) => void handleToggleSetting({ sponsorblock_enabled: e.target.checked })}
                className="accent-rose-500"
              />
            </label>

            {status.sponsorblock_enabled && (
              <div className="flex flex-wrap gap-1.5">
                {ALL_SB_CATS.map((cat) => {
                  const active = status.sponsorblock_categories.includes(cat);
                  const meta = SPONSORBLOCK_COLORS[cat];
                  return (
                    <button
                      key={cat}
                      type="button"
                      onClick={() => {
                        const next = active
                          ? status.sponsorblock_categories.filter((c) => c !== cat)
                          : [...status.sponsorblock_categories, cat];
                        void handleToggleSetting({ sponsorblock_categories: next });
                      }}
                      className={`px-2 py-0.5 rounded-md border text-[10.5px] font-medium transition ${
                        active ? meta.badgeCls : "bg-slate-950 border-slate-800 text-slate-500"
                      }`}
                    >
                      {active ? "✓ " : ""}
                      {meta.label}
                    </button>
                  );
                })}
              </div>
            )}

            <label className="flex items-center justify-between text-xs text-slate-200 cursor-pointer pt-1 border-t border-slate-800/70">
              <span>Hide Shorts by default</span>
              <input
                type="checkbox"
                checked={status.hide_shorts_default}
                onChange={(e) => void handleToggleSetting({ hide_shorts_default: e.target.checked })}
                className="accent-rose-500"
              />
            </label>

            <label className="flex items-center justify-between text-xs text-slate-200 cursor-pointer">
              <span>Include Credenza Channels (Alpha, Tube, Sidequest)</span>
              <input
                type="checkbox"
                checked={status.include_credenza_channels}
                onChange={(e) => void handleToggleSetting({ include_credenza_channels: e.target.checked })}
                className="accent-rose-500"
              />
            </label>
          </div>
        )}

        {/* Takeout CSV Import */}
        <div className="rounded-xl bg-slate-900/70 border border-slate-800 p-3.5 space-y-2">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-200">
            <Upload className="w-3.5 h-3.5 text-amber-400" />
            Import Google Takeout Subscriptions
          </div>
          <p className="text-[10.5px] text-slate-400">
            Upload <code className="text-slate-300">subscriptions.csv</code> from Google Takeout as a zero-quota backup.
          </p>
          <input ref={fileRef} type="file" accept=".csv,text/csv" onChange={handleCsvFile} className="hidden" />
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            disabled={busy === "csv"}
            className="w-full py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-200 transition"
          >
            {busy === "csv" ? "Importing…" : "Choose subscriptions.csv"}
          </button>
        </div>
      </div>
    </div>
  );
};
