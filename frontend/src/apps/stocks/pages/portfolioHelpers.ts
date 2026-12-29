import type { HoldingStance } from "../utils/portfolioStance";

export type SortKey =
  | "symbol"
  | "market_value"
  | "weight_pct"
  | "day_pnl"
  | "total_pnl"
  | "total_pnl_pct"
  | "annual_dividend"
  | "composite_score"
  | "model_upside_pct"
  | "change_1w_pct"
  | "rsi_14"
  | "stance";

export type PortfolioTab = "holdings" | "charts" | "sold" | "activity" | "dividends" | "ai";

export function shortTierLabel(tier?: string | null): string {
  if (!tier) return "";
  if (tier === "Strong Buy") return "SB";
  if (tier === "Hold / Watch") return "Hold";
  if (tier === "Caution") return "Caut";
  return tier;
}

export function shortCycleLabel(level?: string | null): string {
  if (!level) return "Est";
  if (level === "Moderate") return "Mod";
  if (level === "Elevated") return "Elev";
  return level;
}

export function formatShortEarningsBadge(raw?: string | null, dEarn?: number | null): string | null {
  if (!raw) return null;
  if (dEarn != null && dEarn >= 0) return `E ${dEarn}d`;
  const iso = String(raw).trim().slice(0, 10);
  if (/^\d{4}-\d{2}-\d{2}$/.test(iso)) {
    const dt = new Date(`${iso}T00:00:00`);
    if (!Number.isNaN(dt.getTime())) {
      return `E ${dt.toLocaleDateString("en-US", { month: "short", day: "numeric" })}`;
    }
  }
  return `E ${raw}`;
}

export function stanceBadgeCls(tone: HoldingStance["tone"]): string {
  if (tone === "rose") return "bg-rose-500/15 border-rose-500/45 text-rose-300";
  if (tone === "amber") return "bg-amber-500/15 border-amber-500/45 text-amber-300";
  if (tone === "cyan") return "bg-cyan-500/15 border-cyan-500/45 text-cyan-300";
  if (tone === "emerald") return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
  return "bg-slate-800/80 border-slate-700 text-slate-300";
}

export function fmtCompactUsd(val: number): string {
  const abs = Math.abs(val);
  const sign = val < 0 ? "-" : "";
  if (abs >= 1_000_000) return `${sign}$${(abs / 1_000_000).toFixed(2).replace(/\.00$/, "")}M`;
  if (abs >= 1_000) return `${sign}$${(abs / 1_000).toFixed(1).replace(/\.0$/, "")}k`;
  return `${sign}$${Math.round(abs).toLocaleString("en-US")}`;
}

export function fmtSignedCurrency(val: number): string {
  const sign = val >= 0 ? "+" : "-";
  return `${sign}$${Math.abs(val).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function fmtMoney(val: number): string {
  return `$${val.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function formatNextDivDate(
  exDivDate?: string | null,
  payoutDate?: string | null,
  freq?: string | null
): { label: string; tone: "amber" | "cyan" | "emerald" | "muted"; title: string } | null {
  const parseLocal = (raw?: string | null): Date | null => {
    if (!raw) return null;
    const iso = String(raw).trim().slice(0, 10);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(iso)) return null;
    const d = new Date(`${iso}T00:00:00`);
    return Number.isNaN(d.getTime()) ? null : d;
  };
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const daysUntil = (d: Date) => Math.round((d.getTime() - today.getTime()) / 86_400_000);
  const shortFmt = (d: Date) =>
    d.toLocaleDateString("en-US", { month: "short", day: "numeric" });

  const exD = parseLocal(exDivDate);
  const payD = parseLocal(payoutDate);
  if (!exD && !payD) return null;

  const metaParts: string[] = [];
  if (exDivDate) metaParts.push(`Ex-Div: ${String(exDivDate).slice(0, 10)}`);
  if (payoutDate) metaParts.push(`Pay Date: ${String(payoutDate).slice(0, 10)}`);
  if (freq) metaParts.push(`Frequency: ${freq}`);
  const title = metaParts.join(" · ");

  const daysEx = exD ? daysUntil(exD) : null;
  const daysPay = payD ? daysUntil(payD) : null;

  if (exD && daysEx !== null && daysEx >= 0) {
    return {
      label: daysEx <= 14 ? `Ex ${shortFmt(exD)} · ${daysEx}d` : `Ex ${shortFmt(exD)}`,
      tone: daysEx <= 14 ? "amber" : "cyan",
      title,
    };
  }
  if (payD && daysPay !== null && daysPay >= 0) {
    return {
      label: `Pay ${shortFmt(payD)}`,
      tone: "emerald",
      title,
    };
  }
  if (exD) {
    return { label: `Ex ${shortFmt(exD)}`, tone: "muted", title };
  }
  if (payD) {
    return { label: `Pay ${shortFmt(payD)}`, tone: "muted", title };
  }
  return null;
}

export function gradeBadgeStyle(grade: string): string {
  if (grade.startsWith("A")) return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
  if (grade.startsWith("B")) return "bg-cyan-500/15 border-cyan-500/40 text-cyan-300";
  if (grade.startsWith("C")) return "bg-amber-500/15 border-amber-500/40 text-amber-300";
  return "bg-rose-500/15 border-rose-500/40 text-rose-300";
}

export function sleeveBadge(sleeve?: string): { label: string; cls: string; title: string } {
  const s = String(sleeve || "core").toLowerCase();
  if (s === "swing") {
    return {
      label: "Swing",
      cls: "bg-amber-500/15 border-amber-500/40 text-amber-300",
      title: "Tactical Swing sleeve: strict stop & profit-target discipline",
    };
  }
  if (s === "turnaround") {
    return {
      label: "Turn",
      cls: "bg-violet-500/15 border-violet-500/40 text-violet-300",
      title: "Turnaround / Income sleeve: wider stop tolerance through thesis reset",
    };
  }
  return {
    label: "Core",
    cls: "bg-cyan-500/15 border-cyan-500/35 text-cyan-300",
    title: "Core Compounder sleeve: tolerate normal pullbacks unless thesis or cap breaks",
  };
}
