import React from "react";

interface RosterBadgeProps {
  rosterStatus?: string;
  rosterStatusDesc?: string;
  derivedRole?: string;
  on40Man?: boolean | null;
  depthPos?: string;
  depthOrder?: number | null;
  lineupSlot?: number | null;
  platoonNote?: string;
  compact?: boolean;
}

export function isPlayerIlStatus(status?: string): boolean {
  const s = (status || "").trim().toUpperCase();
  return s.startsWith("IL") || s === "SUSP" || s === "DL";
}

function getStatusPill(status: string): { label: string; cls: string } | null {
  const s = status.trim().toUpperCase();
  if (!s || s === "ACT" || s === "40M") return null;
  if (s === "IL-60" || s === "SUSP") {
    return {
      label: s,
      cls: "bg-rose-500/20 border-rose-500/45 text-rose-300",
    };
  }
  if (s.startsWith("IL") || s === "DL") {
    return {
      label: s,
      cls: "bg-amber-500/20 border-rose-500/40 text-amber-200",
    };
  }
  if (s === "MIN" || s === "NRI") {
    return {
      label: s,
      cls: "bg-slate-800 border-slate-700 text-slate-300",
    };
  }
  return {
    label: s,
    cls: "bg-slate-800 border-slate-700 text-slate-300",
  };
}

function getRolePill(role: string, compact: boolean): { label: string; cls: string } | null {
  const r = role.trim().toUpperCase();
  if (!r) return null;
  if (r === "CL") {
    return {
      label: "CL",
      cls: "bg-emerald-500/20 border-emerald-500/40 text-emerald-300",
    };
  }
  if (r === "COMM") {
    return {
      label: "COMM",
      cls: "bg-amber-500/20 border-amber-500/40 text-amber-300",
    };
  }
  if (r === "SU1" || r === "SU2") {
    return {
      label: r,
      cls: "bg-cyan-500/15 border-cyan-500/35 text-cyan-300",
    };
  }
  if (/^SP[1-5]$/.test(r)) {
    return {
      label: r,
      cls: "bg-indigo-500/15 border-indigo-500/35 text-indigo-300",
    };
  }
  if (r === "PLAT") {
    return {
      label: "PLAT",
      cls: "bg-amber-500/15 border-amber-500/35 text-amber-300",
    };
  }
  if (/^#[1-9]$/.test(r)) {
    return {
      label: r,
      cls: "bg-sky-500/15 border-sky-500/35 text-sky-300",
    };
  }
  if (!compact && (r === "START" || r === "BN" || r === "MR" || r === "SP-D")) {
    return {
      label: r,
      cls: "bg-slate-900 border-slate-700 text-slate-300",
    };
  }
  return null;
}

export const RosterBadge: React.FC<RosterBadgeProps> = ({
  rosterStatus,
  rosterStatusDesc,
  derivedRole,
  on40Man,
  depthPos,
  depthOrder,
  lineupSlot,
  platoonNote,
  compact = false,
}) => {
  const statusPill = getStatusPill(rosterStatus || "");
  const rolePill = getRolePill(derivedRole || "", compact);
  const showNon40 = on40Man === false && !statusPill && !compact;

  if (!statusPill && !rolePill && !showNon40) {
    return null;
  }

  const tooltipParts: string[] = [];
  if (rosterStatusDesc || rosterStatus) {
    tooltipParts.push(`Status: ${rosterStatusDesc || rosterStatus}`);
  }
  if (derivedRole) {
    tooltipParts.push(`Role: ${derivedRole}`);
  }
  if (lineupSlot) {
    tooltipParts.push(`Batting Order: #${lineupSlot}`);
  }
  if (depthPos && depthOrder) {
    tooltipParts.push(`MLB Depth: ${depthPos} #${depthOrder}`);
  } else if (depthPos) {
    tooltipParts.push(`Depth Pos: ${depthPos}`);
  }
  if (on40Man !== null && on40Man !== undefined) {
    tooltipParts.push(on40Man ? "40-Man Roster: Yes" : "Non-40-Man");
  }
  if (platoonNote) {
    tooltipParts.push(`Note: ${platoonNote}`);
  }
  const titleText = tooltipParts.join(" · ");

  return (
    <span className="inline-flex items-center gap-1" title={titleText}>
      {statusPill && (
        <span
          className={`px-1.5 py-0.5 rounded border text-[9px] font-bold uppercase tracking-tight leading-none ${statusPill.cls}`}
        >
          {statusPill.label}
        </span>
      )}
      {rolePill && (
        <span
          className={`px-1.5 py-0.5 rounded border text-[9px] font-bold uppercase tracking-tight leading-none ${rolePill.cls}`}
        >
          {rolePill.label}
        </span>
      )}
      {showNon40 && (
        <span className="px-1.5 py-0.5 rounded border border-slate-700 bg-slate-900 text-slate-400 text-[9px] font-semibold leading-none">
          Non-40
        </span>
      )}
    </span>
  );
};
