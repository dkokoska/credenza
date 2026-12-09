import React, { useEffect, useState } from "react";
import {
  CheckCircle2,
  ExternalLink,
  GitCompare,
  Loader2,
  Newspaper,
  RefreshCw,
  Sparkles,
  Star,
  UserPlus,
  X,
} from "lucide-react";
import { baseballApi } from "../api";
import type { BaseballNewsArticle, PlayerDetailResponse } from "../types";
import { ExposureBadge } from "./ExposureBadge";
import { RosterBadge } from "./RosterBadge";

interface Props {
  playerId: number | null;
  source: string;
  draftId?: number;
  onClose: () => void;
  onUpdated: () => void;
  onOpenTeamDepthChart?: (team: string) => void;
  isCompared?: boolean;
  onToggleCompare?: (playerId: number) => void;
}

function fmtStat(val: unknown, decimals = 0): string {
  if (val === null || val === undefined || val === "") return "—";
  const n = Number(val);
  if (!Number.isFinite(n)) return "—";
  if (decimals === 3) return n.toFixed(3).replace(/^0(?=\.)/, "");
  return n.toFixed(decimals);
}

function verdictCls(verdict: string): string {
  if (verdict === "Target") return "bg-emerald-500/15 border-emerald-500/35 text-emerald-300";
  if (verdict === "Sleeper") return "bg-cyan-500/15 border-cyan-500/35 text-cyan-300";
  if (verdict === "Fade") return "bg-rose-500/15 border-rose-500/35 text-rose-300";
  return "bg-amber-500/15 border-amber-500/35 text-amber-300";
}

function statcastTier(
  raw: unknown,
  thresholds: [number, number, number, number],
  lowerIsBetter = false
): { tierLabel: string; textCls: string; boxCls: string } {
  if (raw === null || raw === undefined || raw === "") {
    return {
      tierLabel: "No Data",
      textCls: "text-slate-600",
      boxCls: "bg-slate-950/50 border-slate-800/70",
    };
  }
  const n = Number(raw);
  if (!Number.isFinite(n)) {
    return {
      tierLabel: "No Data",
      textCls: "text-slate-600",
      boxCls: "bg-slate-950/50 border-slate-800/70",
    };
  }
  const [elite, plus, avg, below] = thresholds;
  const isElite = lowerIsBetter ? n <= elite : n >= elite;
  const isPlus = lowerIsBetter ? n <= plus : n >= plus;
  const isAvg = lowerIsBetter ? n <= avg : n >= avg;
  const isBelow = lowerIsBetter ? n <= below : n >= below;

  if (isElite) {
    return {
      tierLabel: "Elite",
      textCls: "text-emerald-300",
      boxCls: "bg-emerald-500/[0.08] border-emerald-500/40",
    };
  }
  if (isPlus) {
    return {
      tierLabel: "Plus",
      textCls: "text-cyan-300",
      boxCls: "bg-cyan-500/[0.06] border-cyan-500/30",
    };
  }
  if (isAvg) {
    return {
      tierLabel: "Average",
      textCls: "text-slate-200",
      boxCls: "bg-slate-950/70 border-slate-800",
    };
  }
  if (isBelow) {
    return {
      tierLabel: "Below Avg",
      textCls: "text-amber-300",
      boxCls: "bg-amber-500/[0.05] border-amber-500/30",
    };
  }
  return {
    tierLabel: "Poor",
    textCls: "text-rose-400",
    boxCls: "bg-rose-500/[0.07] border-rose-500/35",
  };
}

export const PlayerCardDrawer: React.FC<Props> = ({
  playerId,
  source,
  draftId,
  onClose,
  onUpdated,
  onOpenTeamDepthChart,
  isCompared,
  onToggleCompare,
}) => {
  const [detail, setDetail] = useState<PlayerDetailResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [status, setStatus] = useState("available");
  const [priceInput, setPriceInput] = useState("");
  const [tag, setTag] = useState("");
  const [notes, setNotes] = useState("");
  const [savingDraft, setSavingDraft] = useState(false);
  const [savedNotice, setSavedNotice] = useState(false);
  const [scouting, setScouting] = useState(false);
  const [playerNews, setPlayerNews] = useState<BaseballNewsArticle[]>([]);
  const [loadingNews, setLoadingNews] = useState(false);

  useEffect(() => {
    if (playerId === null) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    setPlayerNews([]);
    baseballApi
      .getPlayerDetail(playerId, source, draftId)
      .then((res) => {
        if (cancelled) return;
        setDetail(res);
        setStatus(res.player.draft_status || "available");
        setPriceInput(
          res.player.drafted_price !== null && res.player.drafted_price !== undefined
            ? String(res.player.drafted_price)
            : ""
        );
        setTag(res.player.tag || "");
        setNotes(res.player.notes || "");
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load player card");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    setLoadingNews(true);
    baseballApi
      .getPlayerNews(playerId, 6)
      .then((arts) => {
        if (!cancelled) setPlayerNews(arts);
      })
      .catch(() => {
        // Ignore news fetch failure inside player drawer
      })
      .finally(() => {
        if (!cancelled) setLoadingNews(false);
      });

    return () => {
      cancelled = true;
    };
  }, [playerId, source, draftId]);

  if (playerId === null) return null;

  const handleSaveDraft = async () => {
    if (!detail) return;
    setSavingDraft(true);
    setSavedNotice(false);
    setError(null);
    try {
      const parsedPrice = priceInput.trim() === "" ? null : Number(priceInput);
      await baseballApi.updateDraftState(
        detail.player.player_id,
        {
          status,
          drafted_price: Number.isFinite(parsedPrice) ? parsedPrice : null,
          tag,
          notes,
        },
        source,
        draftId
      );
      setSavedNotice(true);
      setTimeout(() => setSavedNotice(false), 2500);
      onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save draft notes");
    } finally {
      setSavingDraft(false);
    }
  };

  const handleRunScout = async (force = false) => {
    if (!detail) return;
    setScouting(true);
    setError(null);
    try {
      const ai = await baseballApi.generateAiScout(detail.player.player_id, force);
      setDetail((prev) => (prev ? { ...prev, ai_scout: ai } : prev));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate AI scouting report");
    } finally {
      setScouting(false);
    }
  };

  const p = detail?.player;
  const sc = p?.statcast || {};
  const season = detail?.season_stats;
  const spring = detail?.spring_stats;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-xs">
      <div className="w-full max-w-2xl bg-[#0b1120] border-l border-slate-800 h-full overflow-y-auto shadow-2xl flex flex-col">
        {/* Top bar */}
        <div className="sticky top-0 z-10 bg-[#0d1424]/95 backdrop-blur border-b border-slate-800 px-5 py-4 flex items-center justify-between gap-3">
          {p ? (
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <h2 className="text-lg font-bold text-slate-100">{p.name}</h2>
                <span className="px-2 py-0.5 rounded bg-slate-800 text-xs font-semibold text-amber-300">
                  {p.positions || p.primary_pos}
                </span>
                {p.team && (
                  <button
                    type="button"
                    onClick={() => onOpenTeamDepthChart?.(p.team)}
                    className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 hover:border-amber-400/50 text-xs text-slate-300 hover:text-amber-300 transition"
                    title={`Open ${p.team} Depth Chart`}
                  >
                    {p.team}
                  </button>
                )}
                {p.park_factor && (
                  <span
                    className={`px-2 py-0.5 rounded border text-[11px] font-semibold tabular-nums ${
                      p.park_factor.tier === "hitter"
                        ? "bg-amber-500/15 border-amber-500/40 text-amber-200"
                        : p.park_factor.tier === "pitcher"
                        ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-200"
                        : "bg-slate-900 border-slate-800 text-slate-300"
                    }`}
                    title={`${p.park_factor.label} · Overall ${p.park_factor.overall} · HR ${p.park_factor.hr} · Runs ${p.park_factor.runs}`}
                  >
                    Park {p.park_factor.overall} · HR {p.park_factor.hr}
                  </span>
                )}
                {p.age && <span className="text-xs text-slate-400">Age {p.age}</span>}
                <RosterBadge
                  rosterStatus={p.roster_status}
                  rosterStatusDesc={p.roster_status_desc}
                  derivedRole={p.derived_role}
                  on40Man={p.on_40_man}
                  depthPos={p.depth_pos}
                  depthOrder={p.depth_order}
                  lineupSlot={p.lineup_slot}
                  platoonNote={p.platoon_note}
                />
                <ExposureBadge
                  exposureCount={p.exposure_count}
                  totalDrafts={p.exposure_total_drafts}
                  exposurePct={p.exposure_pct}
                  ownedDraftNames={p.owned_draft_names}
                  showSingle
                />
              </div>
              <div className="text-xs text-slate-400 mt-0.5 flex flex-wrap items-center gap-3">
                <span>Overall Rank: #{p.overall_rank || "—"}</span>
                <span>
                  Pos Rank: {p.primary_pos} #{p.pos_rank || "—"}
                </span>
                {p.adp !== null && p.adp !== undefined && (
                  <span className="inline-flex items-center gap-1.5">
                    <span>
                      ADP: {p.adp.toFixed(1)}
                      {p.adp_min && p.adp_max ? ` (${Math.round(p.adp_min)}–${Math.round(p.adp_max)})` : ""}
                    </span>
                    {p.adp_delta !== null && p.adp_delta !== undefined && Math.abs(p.adp_delta) >= 0.5 && (
                      <span
                        className={`px-1.5 py-0.2 rounded text-[10px] font-bold tabular-nums ${
                          p.adp_delta > 0
                            ? "bg-emerald-500/15 text-emerald-300"
                            : "bg-rose-500/15 text-rose-300"
                        }`}
                        title="30-day NFBC ADP trend"
                      >
                        {p.adp_delta > 0
                          ? `↑${Math.round(p.adp_delta)} (30d)`
                          : `↓${Math.round(Math.abs(p.adp_delta))} (30d)`}
                      </span>
                    )}
                  </span>
                )}
              </div>
            </div>
          ) : (
            <div className="text-sm font-semibold text-slate-300">Player Scouting Card</div>
          )}

          <div className="flex items-center gap-2 shrink-0">
            {p && onToggleCompare && (
              <button
                type="button"
                onClick={() => onToggleCompare(p.player_id)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-semibold transition ${
                  isCompared
                    ? "bg-amber-500/20 border-amber-400 text-amber-200"
                    : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-200"
                }`}
              >
                <GitCompare className="w-3.5 h-3.5" />
                {isCompared ? "Comparing" : "+ Compare"}
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        <div className="p-5 space-y-5 flex-1">
          {error && (
            <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
              {error}
            </div>
          )}

          {loading || !p ? (
            <div className="py-16 text-center text-sm text-slate-400">
              <Loader2 className="w-5 h-5 animate-spin mx-auto mb-2 text-amber-400" />
              Loading player profile...
            </div>
          ) : (
            <>
              {(p.roster_status || p.derived_role || p.depth_pos || p.platoon_note) && (
                <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                      Roster &amp; Depth
                    </span>
                    <RosterBadge
                      rosterStatus={p.roster_status}
                      rosterStatusDesc={p.roster_status_desc}
                      derivedRole={p.derived_role}
                      on40Man={p.on_40_man}
                      depthPos={p.depth_pos}
                      depthOrder={p.depth_order}
                      lineupSlot={p.lineup_slot}
                      platoonNote={p.platoon_note}
                    />
                    {p.roster_status_desc && p.roster_status_desc !== p.roster_status && (
                      <span className="text-slate-300">{p.roster_status_desc}</span>
                    )}
                    {p.depth_pos && (
                      <span className="text-slate-400">
                        Depth: <strong className="text-slate-200">{p.depth_pos}{p.depth_order ? ` #${p.depth_order}` : ""}</strong>
                      </span>
                    )}
                    {p.lineup_slot && (
                      <span className="text-sky-300 font-semibold">Lineup #{p.lineup_slot}</span>
                    )}
                    {p.platoon_note && (
                      <span className="text-amber-300">{p.platoon_note}</span>
                    )}
                  </div>
                  {p.roster_source && (
                    <span className="text-[10px] text-slate-500">src: {p.roster_source}</span>
                  )}
                </div>
              )}

              {/* Roto Valuation Summary Strip */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3">
                  <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
                    Auction Value
                  </div>
                  <div
                    className={`text-xl font-bold tabular-nums mt-0.5 ${
                      p.dollars >= 20
                        ? "text-emerald-400"
                        : p.dollars >= 8
                        ? "text-amber-300"
                        : "text-slate-300"
                    }`}
                  >
                    ${p.dollars.toFixed(1)}
                  </div>
                </div>
                <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3">
                  <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
                    Total / VAR Z
                  </div>
                  <div className="text-lg font-bold text-cyan-300 tabular-nums mt-0.5">
                    {p.total_z >= 0 ? `+${p.total_z.toFixed(2)}` : p.total_z.toFixed(2)}{" "}
                    <span className="text-xs text-slate-400 font-normal">
                      ({p.var_z >= 0 ? `+${p.var_z.toFixed(1)}` : p.var_z.toFixed(1)} VAR)
                    </span>
                  </div>
                </div>
                <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3">
                  <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
                    ADP Value Gap
                  </div>
                  <div
                    className={`text-lg font-bold tabular-nums mt-0.5 ${
                      p.adp_surplus === null || p.adp_surplus === undefined
                        ? "text-slate-500"
                        : p.adp_surplus >= 2
                        ? "text-emerald-400"
                        : p.adp_surplus <= -2
                        ? "text-rose-400"
                        : "text-slate-200"
                    }`}
                  >
                    {p.adp_surplus !== null && p.adp_surplus !== undefined
                      ? `${p.adp_surplus >= 0 ? "+" : ""}$${p.adp_surplus.toFixed(1)}`
                      : "—"}
                  </div>
                </div>
                <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3">
                  <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
                    Draft Status
                  </div>
                  <div className="text-sm font-semibold text-slate-200 mt-1 capitalize">
                    {p.draft_status.replace("_", " ")}
                    {p.drafted_pick
                      ? ` · Rd ${p.drafted_round} (#${p.drafted_pick})`
                      : p.drafted_price
                      ? ` ($${p.drafted_price})`
                      : ""}
                  </div>
                </div>
              </div>

              {(p.exposure_count ?? 0) > 0 && (p.exposure_total_drafts ?? 0) > 0 && (
                <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="font-semibold text-slate-200">
                    Portfolio Exposure:{" "}
                    <span className="text-cyan-300 tabular-nums">
                      {p.exposure_count}/{p.exposure_total_drafts} teams ({Math.round(p.exposure_pct ?? 0)}%)
                    </span>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {(p.owned_draft_names ?? []).map((dn) => (
                      <span
                        key={dn}
                        className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] text-slate-300"
                      >
                        {dn}
                      </span>
                    ))}
                  </div>
                </div>
              )}

              {/* Category Breakdown */}
              <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5">
                <div className="text-xs font-bold uppercase tracking-wider text-slate-400">
                  Category Z-Scores &amp; Marginal Dollars
                </div>
                <div className="grid grid-cols-3 sm:grid-cols-5 gap-2">
                  {Object.entries(p.z_by_cat).map(([cat, zVal]) => {
                    const mVal = p.m_by_cat[cat] ?? 0;
                    return (
                      <div
                        key={cat}
                        className="bg-slate-950/70 border border-slate-800 rounded-lg px-2.5 py-2 text-center"
                      >
                        <div className="text-[10px] font-bold text-slate-400">{cat}</div>
                        <div
                          className={`text-sm font-bold tabular-nums mt-0.5 ${
                            mVal >= 3
                              ? "text-emerald-400"
                              : mVal >= 0
                              ? "text-slate-200"
                              : "text-rose-400"
                          }`}
                        >
                          {mVal >= 0 ? `$${mVal.toFixed(1)}` : `-$${Math.abs(mVal).toFixed(1)}`}
                        </div>
                        <div className="text-[10px] text-slate-500 tabular-nums">
                          {zVal >= 0 ? `+${zVal.toFixed(2)}` : zVal.toFixed(2)} Z
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              {p.breakout_score !== null && p.breakout_score !== undefined && (
                <div
                  className={`rounded-xl border p-4 space-y-2 ${
                    p.breakout_signal === "Buy Low"
                      ? "bg-emerald-500/10 border-emerald-500/35"
                      : p.breakout_signal === "Sell High"
                      ? "bg-rose-500/10 border-rose-500/35"
                      : "bg-[#0d1424] border-slate-800"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-bold uppercase tracking-wider text-slate-300">
                        Breakout Radar Signal
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded text-[11px] font-bold tabular-nums ${
                          p.breakout_signal === "Buy Low"
                            ? "bg-emerald-500/20 text-emerald-300"
                            : p.breakout_signal === "Sell High"
                            ? "bg-rose-500/20 text-rose-300"
                            : "bg-slate-800 text-slate-300"
                        }`}
                      >
                        {p.breakout_signal || "Neutral"}{" "}
                        {p.breakout_score > 0 ? `+${p.breakout_score}` : p.breakout_score}
                      </span>
                    </div>
                    {p.breakout_archetypes && p.breakout_archetypes.length > 0 && (
                      <div className="flex flex-wrap gap-1">
                        {p.breakout_archetypes.map((arch) => (
                          <span
                            key={arch}
                            className="px-1.5 py-0.5 rounded bg-slate-950 border border-slate-700 text-[9px] font-bold uppercase text-cyan-300"
                          >
                            {arch.replace("_", " ")}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                  {p.breakout_reasons && p.breakout_reasons.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 text-[11px]">
                      {p.breakout_reasons.map((r, idx) => (
                        <span
                          key={idx}
                          className="px-2 py-0.5 rounded bg-slate-950/90 border border-slate-800 text-slate-200"
                        >
                          {r}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* Spring Training Stats Strip */}
              {spring && (
                <div className="bg-[#0d1424] border border-amber-500/30 rounded-xl px-4 py-3 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-bold uppercase tracking-wider text-amber-300">
                      {detail?.spring_year ?? ""} Spring Training Stats
                    </span>
                    <span className="text-[10px] text-slate-400">Free MLB Stats API (gameType=S)</span>
                  </div>
                  {p.player_type === "batter" ? (
                    <div className="grid grid-cols-4 sm:grid-cols-8 gap-2 text-xs tabular-nums">
                      <div><span className="text-[10px] text-slate-500 block">G</span><strong>{fmtStat(spring.g)}</strong></div>
                      <div><span className="text-[10px] text-slate-500 block">AB</span><strong>{fmtStat(spring.ab)}</strong></div>
                      <div><span className="text-[10px] text-slate-500 block">R</span><strong>{fmtStat(spring.r)}</strong></div>
                      <div><span className="text-[10px] text-slate-500 block">HR</span><strong className="text-amber-300">{fmtStat(spring.hr)}</strong></div>
                      <div><span className="text-[10px] text-slate-500 block">RBI</span><strong>{fmtStat(spring.rbi)}</strong></div>
                      <div><span className="text-[10px] text-slate-500 block">SB</span><strong className="text-emerald-300">{fmtStat(spring.sb)}</strong></div>
                      <div><span className="text-[10px] text-slate-500 block">AVG</span><strong>{fmtStat(spring.avg, 3)}</strong></div>
                      <div><span className="text-[10px] text-slate-500 block">OPS</span><strong className="text-cyan-300">{fmtStat(spring.ops, 3)}</strong></div>
                    </div>
                  ) : (
                    <div className="grid grid-cols-4 sm:grid-cols-7 gap-2 text-xs tabular-nums">
                      <div><span className="text-[10px] text-slate-500 block">G</span><strong>{fmtStat(spring.g)}</strong></div>
                      <div><span className="text-[10px] text-slate-500 block">IP</span><strong>{fmtStat(spring.ip, 1)}</strong></div>
                      <div><span className="text-[10px] text-slate-500 block">W</span><strong>{fmtStat(spring.w)}</strong></div>
                      <div><span className="text-[10px] text-slate-500 block">SV</span><strong className="text-emerald-300">{fmtStat(spring.sv)}</strong></div>
                      <div><span className="text-[10px] text-slate-500 block">K</span><strong className="text-amber-300">{fmtStat(spring.k)}</strong></div>
                      <div><span className="text-[10px] text-slate-500 block">ERA</span><strong className="text-cyan-300">{fmtStat(spring.era, 2)}</strong></div>
                      <div><span className="text-[10px] text-slate-500 block">WHIP</span><strong>{fmtStat(spring.whip, 2)}</strong></div>
                    </div>
                  )}
                </div>
              )}

              {/* Statcast Expected Profile */}
              <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold uppercase tracking-wider text-slate-400">
                    Statcast Profile {detail.season_year ? `(${detail.season_year} MLB Season)` : ""}
                  </span>
                  {season && (
                    <span className="text-[11px] text-slate-400 tabular-nums">
                      {p.player_type === "batter"
                        ? `${fmtStat(season.pa)} PA · ${fmtStat(season.hr)} HR · ${fmtStat(season.avg, 3)} AVG`
                        : `${fmtStat(season.ip, 1)} IP · ${fmtStat(season.k)} SO · ${fmtStat(season.era, 2)} ERA`}
                    </span>
                  )}
                </div>

                {(() => {
                  const tiles: Array<{
                    label: string;
                    raw: unknown;
                    val: string;
                    thresholds: [number, number, number, number];
                    lowerIsBetter?: boolean;
                  }> =
                    p.player_type === "batter"
                      ? [
                          { label: "xBA", raw: sc.xba, val: fmtStat(sc.xba, 3), thresholds: [0.285, 0.265, 0.24, 0.22] },
                          { label: "xSLG", raw: sc.xslg, val: fmtStat(sc.xslg, 3), thresholds: [0.5, 0.45, 0.39, 0.35] },
                          { label: "xwOBA", raw: sc.xwoba, val: fmtStat(sc.xwoba, 3), thresholds: [0.365, 0.335, 0.305, 0.28] },
                          {
                            label: "wOBA",
                            raw: season?.woba ?? sc.woba,
                            val: fmtStat(season?.woba ?? sc.woba, 3),
                            thresholds: [0.365, 0.335, 0.305, 0.28],
                          },
                          {
                            label: "Barrel%",
                            raw: sc.barrel_pct,
                            val: sc.barrel_pct !== null && sc.barrel_pct !== undefined ? `${fmtStat(sc.barrel_pct, 1)}%` : "—",
                            thresholds: [12.0, 9.0, 6.0, 4.0],
                          },
                          {
                            label: "HardHit%",
                            raw: sc.hard_hit_pct,
                            val: sc.hard_hit_pct !== null && sc.hard_hit_pct !== undefined ? `${fmtStat(sc.hard_hit_pct, 1)}%` : "—",
                            thresholds: [48.0, 42.0, 36.0, 31.0],
                          },
                          {
                            label: "Bat Speed",
                            raw: sc.bat_speed,
                            val: sc.bat_speed !== null && sc.bat_speed !== undefined ? `${fmtStat(sc.bat_speed, 1)}` : "—",
                            thresholds: [75.0, 73.0, 70.0, 68.0],
                          },
                          {
                            label: "Squared-Up%",
                            raw: sc.squared_up_pct,
                            val: sc.squared_up_pct !== null && sc.squared_up_pct !== undefined ? `${fmtStat(sc.squared_up_pct, 1)}%` : "—",
                            thresholds: [30.0, 26.5, 22.0, 19.0],
                          },
                          {
                            label: "Sprint Spd",
                            raw: sc.sprint_speed,
                            val: sc.sprint_speed !== null && sc.sprint_speed !== undefined ? `${fmtStat(sc.sprint_speed, 1)}` : "—",
                            thresholds: [29.0, 28.0, 26.5, 25.5],
                          },
                          {
                            label: "Chase%",
                            raw: sc.chase_pct,
                            val: sc.chase_pct !== null && sc.chase_pct !== undefined ? `${fmtStat(sc.chase_pct, 1)}%` : "—",
                            thresholds: [22.0, 25.5, 30.0, 33.5],
                            lowerIsBetter: true,
                          },
                          {
                            label: "Zone Con%",
                            raw: sc.z_contact_pct,
                            val: sc.z_contact_pct !== null && sc.z_contact_pct !== undefined ? `${fmtStat(sc.z_contact_pct, 1)}%` : "—",
                            thresholds: [88.0, 84.5, 79.0, 75.0],
                          },
                          { label: "2H OPS", raw: sc.h2_ops, val: fmtStat(sc.h2_ops, 3), thresholds: [0.86, 0.78, 0.7, 0.64] },
                        ]
                      : [
                          { label: "xERA", raw: sc.xera, val: fmtStat(sc.xera, 2), thresholds: [3.0, 3.55, 4.25, 4.75], lowerIsBetter: true },
                          {
                            label: "FIP",
                            raw: season?.fip ?? sc.fip,
                            val: fmtStat(season?.fip ?? sc.fip, 2),
                            thresholds: [3.1, 3.6, 4.25, 4.75],
                            lowerIsBetter: true,
                          },
                          {
                            label: "xFIP",
                            raw: season?.xfip ?? sc.xfip,
                            val: fmtStat(season?.xfip ?? sc.xfip, 2),
                            thresholds: [3.2, 3.65, 4.25, 4.75],
                            lowerIsBetter: true,
                          },
                          {
                            label: "K-BB%",
                            raw: season?.k_bb_pct ?? sc.k_bb_pct,
                            val:
                              (season?.k_bb_pct ?? sc.k_bb_pct) !== null && (season?.k_bb_pct ?? sc.k_bb_pct) !== undefined
                                ? `${fmtStat(season?.k_bb_pct ?? sc.k_bb_pct, 1)}%`
                                : "—",
                            thresholds: [21.0, 16.5, 11.5, 8.0],
                          },
                          {
                            label: "Barrel%",
                            raw: sc.barrel_pct,
                            val: sc.barrel_pct !== null && sc.barrel_pct !== undefined ? `${fmtStat(sc.barrel_pct, 1)}%` : "—",
                            thresholds: [5.5, 7.0, 9.0, 10.8],
                            lowerIsBetter: true,
                          },
                          { label: "Stuff+", raw: sc.stuff_plus, val: fmtStat(sc.stuff_plus, 0), thresholds: [112, 105, 96, 90] },
                          {
                            label: "FB Velo",
                            raw: sc.fb_velo,
                            val: sc.fb_velo !== null && sc.fb_velo !== undefined ? `${fmtStat(sc.fb_velo, 1)}` : "—",
                            thresholds: [96.5, 95.0, 92.8, 91.0],
                          },
                          {
                            label: "Whiff%",
                            raw: sc.whiff_pct,
                            val: sc.whiff_pct !== null && sc.whiff_pct !== undefined ? `${fmtStat(sc.whiff_pct, 1)}%` : "—",
                            thresholds: [31.0, 27.5, 23.0, 20.0],
                          },
                          {
                            label: "Chase%",
                            raw: sc.chase_pct,
                            val: sc.chase_pct !== null && sc.chase_pct !== undefined ? `${fmtStat(sc.chase_pct, 1)}%` : "—",
                            thresholds: [32.5, 29.5, 26.0, 23.5],
                          },
                          {
                            label: "GB%",
                            raw: sc.gb_pct,
                            val: sc.gb_pct !== null && sc.gb_pct !== undefined ? `${fmtStat(sc.gb_pct, 1)}%` : "—",
                            thresholds: [52.0, 46.5, 39.0, 34.0],
                          },
                          {
                            label: "CSW%",
                            raw: sc.csw_pct,
                            val: sc.csw_pct !== null && sc.csw_pct !== undefined ? `${fmtStat(sc.csw_pct, 1)}%` : "—",
                            thresholds: [31.0, 28.8, 26.0, 24.0],
                          },
                          { label: "2H ERA", raw: sc.h2_era, val: fmtStat(sc.h2_era, 2), thresholds: [2.9, 3.55, 4.3, 4.85], lowerIsBetter: true },
                        ];

                  return (
                    <>
                      <div className="grid grid-cols-3 sm:grid-cols-6 gap-2 text-center text-xs">
                        {tiles.map((m) => {
                          const tier = statcastTier(m.raw, m.thresholds, m.lowerIsBetter);
                          return (
                            <div
                              key={m.label}
                              title={`${m.label}: ${m.val} (${tier.tierLabel})`}
                              className={`border rounded-lg p-2 transition ${tier.boxCls}`}
                            >
                              <div className="text-[10px] text-slate-400">{m.label}</div>
                              <div className={`font-bold tabular-nums mt-0.5 ${tier.textCls}`}>{m.val}</div>
                            </div>
                          );
                        })}
                      </div>
                      <div className="flex flex-wrap items-center justify-end gap-3 text-[10px] text-slate-500 pt-0.5">
                        <span className="inline-flex items-center gap-1">
                          <span className="w-2 h-2 rounded-full bg-emerald-400" /> Elite
                        </span>
                        <span className="inline-flex items-center gap-1">
                          <span className="w-2 h-2 rounded-full bg-cyan-400" /> Plus
                        </span>
                        <span className="inline-flex items-center gap-1">
                          <span className="w-2 h-2 rounded-full bg-slate-300" /> Avg
                        </span>
                        <span className="inline-flex items-center gap-1">
                          <span className="w-2 h-2 rounded-full bg-amber-400" /> Below
                        </span>
                        <span className="inline-flex items-center gap-1">
                          <span className="w-2 h-2 rounded-full bg-rose-400" /> Poor
                        </span>
                      </div>
                    </>
                  );
                })()}
              </div>

              {/* Multi-System Projections Comparison */}
              {detail.projections.length > 0 && (
                <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5">
                  <div className="text-xs font-bold uppercase tracking-wider text-slate-400">
                    Projection Systems Breakdown
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs text-left">
                      <thead>
                        <tr className="border-b border-slate-800 text-[10px] uppercase text-slate-500">
                          <th className="py-1.5 pr-3">System</th>
                          {p.player_type === "batter" ? (
                            <>
                              <th className="py-1.5 px-2 text-right">PA</th>
                              <th className="py-1.5 px-2 text-right">R</th>
                              <th className="py-1.5 px-2 text-right">HR</th>
                              <th className="py-1.5 px-2 text-right">RBI</th>
                              <th className="py-1.5 px-2 text-right">SB</th>
                              <th className="py-1.5 px-2 text-right">AVG</th>
                              <th className="py-1.5 px-2 text-right">OBP</th>
                              <th className="py-1.5 pl-2 text-right">OPS</th>
                            </>
                          ) : (
                            <>
                              <th className="py-1.5 px-2 text-right">IP</th>
                              <th className="py-1.5 px-2 text-right">W</th>
                              <th className="py-1.5 px-2 text-right">QS</th>
                              <th className="py-1.5 px-2 text-right">SV</th>
                              <th className="py-1.5 px-2 text-right">SO</th>
                              <th className="py-1.5 px-2 text-right">ERA</th>
                              <th className="py-1.5 px-2 text-right">WHIP</th>
                              <th className="py-1.5 pl-2 text-right">K/9</th>
                            </>
                          )}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800/60 tabular-nums">
                        {detail.projections.map((proj) => {
                          const s = proj.stats;
                          return (
                            <tr key={`${proj.system_name}-${proj.season}`}>
                              <td className="py-1.5 pr-3 font-semibold text-amber-300 whitespace-nowrap">
                                {proj.system_name}{" "}
                                <span className="text-[10px] text-slate-500 font-normal">
                                  ({proj.season})
                                </span>
                              </td>
                              {p.player_type === "batter" ? (
                                <>
                                  <td className="py-1.5 px-2 text-right">{fmtStat(s.pa)}</td>
                                  <td className="py-1.5 px-2 text-right">{fmtStat(s.r)}</td>
                                  <td className="py-1.5 px-2 text-right font-semibold text-slate-200">{fmtStat(s.hr)}</td>
                                  <td className="py-1.5 px-2 text-right">{fmtStat(s.rbi)}</td>
                                  <td className="py-1.5 px-2 text-right">{fmtStat(s.sb)}</td>
                                  <td className="py-1.5 px-2 text-right">{fmtStat(s.avg, 3)}</td>
                                  <td className="py-1.5 px-2 text-right">{fmtStat(s.obp, 3)}</td>
                                  <td className="py-1.5 pl-2 text-right">{fmtStat(s.ops, 3)}</td>
                                </>
                              ) : (
                                <>
                                  <td className="py-1.5 px-2 text-right">{fmtStat(s.ip, 1)}</td>
                                  <td className="py-1.5 px-2 text-right">{fmtStat(s.w)}</td>
                                  <td className="py-1.5 px-2 text-right">{fmtStat(s.qs)}</td>
                                  <td className="py-1.5 px-2 text-right">{fmtStat(s.sv)}</td>
                                  <td className="py-1.5 px-2 text-right font-semibold text-slate-200">{fmtStat(s.k)}</td>
                                  <td className="py-1.5 px-2 text-right">{fmtStat(s.era, 2)}</td>
                                  <td className="py-1.5 px-2 text-right">{fmtStat(s.whip, 2)}</td>
                                  <td className="py-1.5 pl-2 text-right">{fmtStat(s.k9, 2)}</td>
                                </>
                              )}
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* Draft & Watchlist Notes */}
              <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                    <UserPlus className="w-3.5 h-3.5 text-amber-400" />
                    Draft Board &amp; Scouting Notes
                  </span>
                  {savedNotice && (
                    <span className="inline-flex items-center gap-1 text-xs text-emerald-400 font-medium">
                      <CheckCircle2 className="w-3.5 h-3.5" /> Saved
                    </span>
                  )}
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">
                  <label className="space-y-1">
                    <span className="text-slate-400 block">Draft Status</span>
                    <select
                      value={status}
                      onChange={(e) => setStatus(e.target.value)}
                      className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                    >
                      <option value="available">Available</option>
                      <option value="my_team">My Team</option>
                      <option value="drafted">Drafted (Other)</option>
                    </select>
                  </label>
                  <label className="space-y-1">
                    <span className="text-slate-400 block">Draft Price ($)</span>
                    <input
                      type="number"
                      min={0}
                      value={priceInput}
                      onChange={(e) => setPriceInput(e.target.value)}
                      placeholder="e.g. 24"
                      className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-slate-400 block">Tag</span>
                    <select
                      value={tag}
                      onChange={(e) => setTag(e.target.value)}
                      className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                    >
                      <option value="">None</option>
                      <option value="target">Target</option>
                      <option value="sleeper">Sleeper</option>
                      <option value="avoid">Avoid</option>
                    </select>
                  </label>
                </div>

                <textarea
                  rows={2}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Add personal draft notes (max bid ceiling, injury monitor, platoon split)..."
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 placeholder:text-slate-500"
                />

                <button
                  type="button"
                  onClick={handleSaveDraft}
                  disabled={savingDraft}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-semibold disabled:opacity-50"
                >
                  <Star className="w-3.5 h-3.5" />
                  {savingDraft ? "Saving..." : "Save Draft State"}
                </button>
              </div>

              {/* Recent News & Transactions */}
              {(loadingNews || playerNews.length > 0) && (
                <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-300">
                      <Newspaper className="w-3.5 h-3.5 text-cyan-400" />
                      Recent News &amp; Transactions
                    </div>
                    {loadingNews && <Loader2 className="w-3.5 h-3.5 animate-spin text-slate-500" />}
                  </div>
                  {playerNews.length > 0 && (
                    <div className="divide-y divide-slate-800/70">
                      {playerNews.map((art, i) => (
                        <div key={`${art.url}-${i}`} className="py-2 first:pt-0 last:pb-0 space-y-1 text-xs">
                          <div className="flex items-center justify-between gap-2 text-[10px]">
                            <div className="flex items-center gap-1.5">
                              <span className="font-bold text-amber-300">{art.publisher}</span>
                              {(art.topics || []).map((t) => (
                                <span
                                  key={t}
                                  className="px-1.5 py-0.2 rounded bg-slate-900 border border-slate-700 text-slate-300 uppercase"
                                >
                                  {t}
                                </span>
                              ))}
                            </div>
                            <span className="text-slate-500">
                              {art.published_at
                                ? new Date(art.published_at).toLocaleDateString(undefined, {
                                    month: "short",
                                    day: "numeric",
                                  })
                                : ""}
                            </span>
                          </div>
                          <a
                            href={art.url}
                            target="_blank"
                            rel="noreferrer"
                            className="block text-slate-100 hover:text-amber-300 font-medium leading-snug"
                          >
                            {art.title} <ExternalLink className="w-3 h-3 inline text-slate-500 ml-0.5" />
                          </a>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* AI Draft Scout */}
              <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-300">
                    <Sparkles className="w-4 h-4 text-amber-400" />
                    AI Roto Draft Scout
                  </div>
                  <button
                    type="button"
                    disabled={scouting}
                    onClick={() => void handleRunScout(Boolean(detail.ai_scout))}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-amber-300 disabled:opacity-50"
                  >
                    {scouting ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    ) : (
                      <RefreshCw className="w-3.5 h-3.5" />
                    )}
                    {detail.ai_scout ? "Refresh Scout" : "Generate AI Scout"}
                  </button>
                </div>

                {detail.ai_scout ? (
                  <div className="space-y-3 text-xs">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`px-2 py-0.5 rounded border text-[11px] font-bold ${verdictCls(
                          detail.ai_scout.draft_verdict
                        )}`}
                      >
                        {detail.ai_scout.draft_verdict}
                      </span>
                      <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-200 font-semibold">
                        Fair Range: {detail.ai_scout.fair_auction_range}
                      </span>
                      <span className="text-sm font-semibold text-slate-100">
                        {detail.ai_scout.headline}
                      </span>
                    </div>

                    <p className="text-slate-300 leading-relaxed">{detail.ai_scout.summary}</p>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <div className="bg-emerald-500/5 border border-emerald-500/20 rounded-lg p-3 space-y-1">
                        <div className="text-[10px] font-bold uppercase text-emerald-400">
                          Upside Drivers
                        </div>
                        <ul className="space-y-1 text-slate-300 list-disc pl-4">
                          {detail.ai_scout.strengths.map((s, i) => (
                            <li key={i}>{s}</li>
                          ))}
                        </ul>
                      </div>
                      <div className="bg-rose-500/5 border border-rose-500/20 rounded-lg p-3 space-y-1">
                        <div className="text-[10px] font-bold uppercase text-rose-400">
                          Risk Factors
                        </div>
                        <ul className="space-y-1 text-slate-300 list-disc pl-4">
                          {detail.ai_scout.risks.map((r, i) => (
                            <li key={i}>{r}</li>
                          ))}
                        </ul>
                      </div>
                    </div>

                    {detail.ai_scout.statcast_takeaway && (
                      <div className="bg-slate-950/70 border border-slate-800 rounded-lg p-2.5 text-slate-300">
                        <span className="font-semibold text-cyan-300">Statcast Read: </span>
                        {detail.ai_scout.statcast_takeaway}
                      </div>
                    )}
                    {detail.ai_scout.draft_strategy && (
                      <div className="bg-slate-950/70 border border-slate-800 rounded-lg p-2.5 text-slate-300">
                        <span className="font-semibold text-amber-300">Draft Plan: </span>
                        {detail.ai_scout.draft_strategy}
                      </div>
                    )}
                  </div>
                ) : (
                  <p className="text-xs text-slate-500">
                    Click &ldquo;Generate AI Scout&rdquo; to get a Gemini-powered Roto draft verdict, fair auction ceiling, and Statcast skill breakdown.
                  </p>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};
