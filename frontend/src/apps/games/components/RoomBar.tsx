import React, { useEffect, useState } from "react";
import {
  Check,
  Copy,
  Edit3,
  LogOut,
  RefreshCw,
  Users,
  Wifi,
  WifiOff,
} from "lucide-react";
import type { ProjectedRoom } from "../types";

const COLOR_DOT: Record<string, string> = {
  emerald: "bg-emerald-400",
  violet: "bg-violet-400",
  amber: "bg-amber-400",
  sky: "bg-sky-400",
};

const COLOR_PILL: Record<string, string> = {
  emerald: "border-emerald-500/40 bg-emerald-500/10 text-emerald-200",
  violet: "border-violet-500/40 bg-violet-500/10 text-violet-200",
  amber: "border-amber-500/40 bg-amber-500/10 text-amber-200",
  sky: "border-sky-500/40 bg-sky-500/10 text-sky-200",
};

interface Props {
  room: ProjectedRoom;
  playerId: string;
  playerName?: string;
  lanIp: string;
  wsConnected: boolean;
  onUpdateName?: (nextName: string) => void;
  onNewRound: () => void;
  onLeave: () => void;
}

export const RoomBar: React.FC<Props> = ({
  room,
  playerId,
  playerName,
  lanIp,
  wsConnected,
  onUpdateName,
  onNewRound,
  onLeave,
}) => {
  const [copied, setCopied] = useState(false);
  const [confirmNew, setConfirmNew] = useState(false);
  const [editingName, setEditingName] = useState(false);
  const [nameDraft, setNameDraft] = useState(playerName || "");

  useEffect(() => {
    setNameDraft(playerName || "");
  }, [playerName]);

  useEffect(() => {
    setConfirmNew(false);
  }, [room.room_code, room.status]);

  useEffect(() => {
    if (!confirmNew) return;
    const id = window.setTimeout(() => setConfirmNew(false), 3000);
    return () => window.clearTimeout(id);
  }, [confirmNew]);

  const buildJoinUrl = () => {
    const port = window.location.port ? `:${window.location.port}` : "";
    const host =
      window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1"
        ? `${lanIp}${port}`
        : window.location.host;
    return `${window.location.protocol}//${host}/#/games?room=${room.room_code}`;
  };

  const joinUrl = buildJoinUrl();

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(joinUrl);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      window.prompt("Share this URL with your partner's phone on the same Wi-Fi:", joinUrl);
    }
  };

  const handleNewClick = () => {
    if (room.status === "completed") {
      setConfirmNew(false);
      onNewRound();
      return;
    }
    if (!confirmNew) {
      setConfirmNew(true);
      return;
    }
    setConfirmNew(false);
    onNewRound();
  };

  const isDefaultName = !playerName || playerName === "Couch Player";

  return (
    <div className="space-y-2">
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-2.5 flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          <div className="px-2.5 py-1 rounded-lg bg-emerald-500/15 border border-emerald-500/40 text-emerald-300 font-mono text-sm font-bold tracking-widest">
            {room.room_code}
          </div>

          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200 transition"
            title="Copy Wi-Fi invite link for partner's phone"
          >
            {copied ? (
              <>
                <Check className="w-3.5 h-3.5 text-emerald-400" />
                <span className="text-emerald-300">Link Copied</span>
              </>
            ) : (
              <>
                <Copy className="w-3.5 h-3.5 text-cyan-400" />
                <span>Invite Phone</span>
              </>
            )}
          </button>

          <span
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium border ${
              wsConnected
                ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
                : "bg-amber-500/10 border-amber-500/30 text-amber-300"
            }`}
          >
            {wsConnected ? <Wifi className="w-3 h-3" /> : <WifiOff className="w-3 h-3" />}
            {wsConnected ? "Live" : "Syncing"}
          </span>

          <div className="flex flex-wrap items-center gap-1.5">
            {room.players.map((p) => (
              <span
                key={p.id}
                className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-xs border ${
                  COLOR_PILL[p.color] || COLOR_PILL.sky
                }`}
              >
                <span
                  className={`w-2 h-2 rounded-full ${
                    p.connected ? COLOR_DOT[p.color] || "bg-emerald-400" : "bg-slate-500"
                  }`}
                />
                <span className="font-medium truncate max-w-[110px]">
                  {p.name}
                  {p.id === playerId ? " (You)" : ""}
                </span>
              </span>
            ))}
          </div>

          {onUpdateName && (
            editingName ? (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  onUpdateName(nameDraft);
                  setEditingName(false);
                }}
                className="inline-flex items-center gap-1"
              >
                <input
                  type="text"
                  maxLength={28}
                  value={nameDraft}
                  onChange={(e) => setNameDraft(e.target.value)}
                  placeholder="Your Name"
                  autoFocus
                  className="w-28 px-2 py-0.5 rounded-lg bg-slate-900 border border-emerald-500/60 text-xs text-slate-100 focus:outline-none"
                />
                <button
                  type="submit"
                  className="px-2 py-0.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-[11px] font-bold"
                >
                  Save
                </button>
              </form>
            ) : (
              <button
                type="button"
                onClick={() => setEditingName(true)}
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] border transition ${
                  isDefaultName
                    ? "border-amber-500/50 bg-amber-500/10 text-amber-200 hover:bg-amber-500/20"
                    : "border-slate-700 bg-slate-900 text-slate-400 hover:text-slate-200"
                }`}
                title="Change your display name"
              >
                <Edit3 className="w-3 h-3" />
                <span>{isDefaultName ? "Set Your Name" : "Edit Name"}</span>
              </button>
            )
          )}
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={handleNewClick}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-medium transition ${
              confirmNew
                ? "bg-amber-500 hover:bg-amber-400 border-amber-400 text-slate-950 font-bold"
                : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-200"
            }`}
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>{confirmNew ? "Confirm New?" : "New Board"}</span>
          </button>
          <button
            type="button"
            onClick={onLeave}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-rose-950/50 border border-slate-700 hover:border-rose-500/40 text-xs font-medium text-slate-300 hover:text-rose-200 transition"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span>Lobby</span>
          </button>
        </div>
      </div>

      {room.players.length === 1 && room.status === "active" && (
        <div className="px-3 py-1.5 rounded-lg bg-cyan-500/10 border border-cyan-500/30 flex flex-wrap items-center justify-between gap-2 text-[11px] text-cyan-200">
          <span className="inline-flex items-center gap-1.5">
            <Users className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
            <span>
              Waiting for partner — open <code className="font-mono text-cyan-100">{joinUrl}</code> on a second device or join code <strong className="font-mono">{room.room_code}</strong>.
            </span>
          </span>
        </div>
      )}
    </div>
  );
};
