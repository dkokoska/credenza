import React, { useState } from "react";
import { Building2, ExternalLink, Layers, MapPin, UserCheck, Users, Youtube } from "lucide-react";
import type { CompanyProfile } from "../types";
import { fmtCompact, fmtNum, fmtPct } from "../utils/format";

interface Props {
  symbol: string;
  companyName?: string | null;
  sector?: string | null;
  profile?: CompanyProfile | null;
  officialYouTubeUrl?: string | null;
  loading?: boolean;
}

function normalizeUrl(raw?: string | null): string | null {
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;
  if (/^https?:\/\//i.test(trimmed)) return trimmed;
  return `https://${trimmed}`;
}

function displayHost(raw?: string | null): string {
  if (!raw) return "";
  return raw.replace(/^https?:\/\//i, "").replace(/^www\./i, "").replace(/\/+$/, "");
}

export const CompanyProfileCard: React.FC<Props> = ({
  symbol,
  companyName,
  sector,
  profile,
  officialYouTubeUrl,
  loading = false,
}) => {
  const [expanded, setExpanded] = useState(false);

  if (loading && !profile) {
    return (
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 text-xs text-slate-500">
        Loading company profile &amp; business fundamentals...
      </div>
    );
  }

  if (!profile) return null;

  const websiteHref = normalizeUrl(profile.website);
  const displaySector = profile.sector || sector;
  const officersTooltip =
    profile.officers && profile.officers.length > 0
      ? profile.officers.map((o) => (o.title ? `${o.name} (${o.title})` : o.name)).join(" · ")
      : undefined;

  const qualityMetrics = [
    { label: "Revenue (TTM)", value: fmtCompact(profile.total_revenue, true), raw: profile.total_revenue },
    { label: "Free Cash Flow", value: fmtCompact(profile.free_cashflow, true), raw: profile.free_cashflow },
    { label: "Gross Margin", value: fmtPct(profile.gross_margin), raw: profile.gross_margin },
    { label: "Operating Margin", value: fmtPct(profile.operating_margin), raw: profile.operating_margin },
    { label: "Profit Margin", value: fmtPct(profile.profit_margin), raw: profile.profit_margin },
    { label: "ROE", value: fmtPct(profile.roe), raw: profile.roe },
    { label: "EV / EBITDA", value: fmtNum(profile.ev_to_ebitda, 2, "x"), raw: profile.ev_to_ebitda },
    { label: "Price / Book", value: fmtNum(profile.price_to_book, 2, "x"), raw: profile.price_to_book },
    { label: "Inst. Ownership", value: fmtPct(profile.institutional_pct), raw: profile.institutional_pct },
  ].filter((m) => m.raw !== null && m.raw !== undefined);

  const longDesc = (profile.description || "").trim();
  const isLong = longDesc.length > 260;

  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
      {/* Header Row */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 flex-wrap">
          <Building2 className="w-4 h-4 text-cyan-400 shrink-0" />
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
            Company Profile — {companyName || symbol}
          </h3>
          {profile.exchange && (
            <span className="px-2 py-0.5 rounded bg-slate-950 border border-slate-700 text-[10px] font-semibold text-slate-300">
              {profile.exchange}
            </span>
          )}
          {profile.industry && (
            <span className="px-2 py-0.5 rounded bg-cyan-500/10 border border-cyan-500/30 text-[10px] font-medium text-cyan-300">
              {profile.industry}
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
          {displaySector && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-950/70 border border-slate-800 text-slate-300">
              <Layers className="w-3 h-3 text-slate-500" />
              <span>{displaySector}</span>
            </span>
          )}
          {profile.headquarters && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-950/70 border border-slate-800">
              <MapPin className="w-3 h-3 text-slate-500" />
              <span>{profile.headquarters}</span>
            </span>
          )}
          {profile.employees && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-950/70 border border-slate-800 tabular-nums">
              <Users className="w-3 h-3 text-slate-500" />
              <span>{profile.employees.toLocaleString("en-US")} employees</span>
            </span>
          )}
          {profile.ceo && (
            <span
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-950/70 border border-slate-800"
              title={officersTooltip}
            >
              <UserCheck className="w-3 h-3 text-slate-500" />
              <span>Leadership: {profile.ceo}</span>
            </span>
          )}
          {websiteHref && (
            <a
              href={websiteHref}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded bg-slate-950 hover:bg-slate-800 border border-slate-700 text-[11px] text-cyan-300 transition"
              title={`Visit ${websiteHref}`}
            >
              <span>{displayHost(profile.website)}</span>
              <ExternalLink className="w-3 h-3" />
            </a>
          )}
          {officialYouTubeUrl && (
            <a
              href={officialYouTubeUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/40 text-[11px] text-rose-300 font-medium transition"
              title="Open Official Company YouTube Channel"
            >
              <Youtube className="w-3 h-3" />
              <span>YouTube</span>
              <ExternalLink className="w-3 h-3" />
            </a>
          )}
        </div>
      </div>

      {/* Business Description */}
      {longDesc && (
        <div className="space-y-1.5">
          <p
            className={`text-xs text-slate-300 leading-relaxed ${
              !expanded && isLong ? "line-clamp-3" : ""
            }`}
          >
            {longDesc}
          </p>
          {isLong && (
            <button
              type="button"
              onClick={() => setExpanded((v) => !v)}
              className="text-[11px] font-semibold text-cyan-400 hover:text-cyan-300"
            >
              {expanded ? "Show less" : "Read full business summary"}
            </button>
          )}
        </div>
      )}

      {/* Profitability & Quality Strip */}
      {qualityMetrics.length > 0 && (
        <div className="pt-3 border-t border-slate-800/70">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 mb-2">
            Profitability, Cash Flow &amp; Ownership
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 lg:grid-cols-9 gap-2">
            {qualityMetrics.map((m) => (
              <div
                key={m.label}
                className="bg-slate-950/70 border border-slate-800/80 rounded-lg px-2.5 py-2"
              >
                <div className="text-[10px] text-slate-500 truncate">{m.label}</div>
                <div className="text-xs font-bold text-slate-200 tabular-nums mt-0.5">{m.value}</div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
