import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  ClipboardPaste,
  FileUp,
  GitCompare,
  Loader2,
  RefreshCw,
  Search,
  ShieldAlert,
  Users,
} from "lucide-react";
import { baseballApi } from "../api";
import { BreakoutBadge } from "../components/BreakoutBadge";
import { ExposureBadge } from "../components/ExposureBadge";
import { RosterBadge } from "../components/RosterBadge";
import { TagPillButton, type DraftTag } from "../components/TagPillButton";
import type {
  DepthChartPlayer,
  DepthChartsResponse,
  RosterResourceImportResponse,
  RosterSyncResponse,
  SpringSyncResponse,
  TeamDepthChart,
} from "../types";

interface Props {
  source: string;
  draftId?: number;
  dataVersion: number;
  initialTeam?: string | null;
  compareIds?: number[];
  onToggleCompare?: (playerId: number) => void;
  onSelectPlayer: (playerId: number) => void;
  onDataChanged: () => void;
  taggedMap?: Record<number, string>;
  onQuickTag?: (playerId: number, nextTag: DraftTag) => void | Promise<void>;
}

const DIVISION_ORDER = [
  "AL East",
  "AL Central",
  "AL West",
  "NL East",
  "NL Central",
  "NL West",
];

function fmtZ(z: number): string {
  if (!Number.isFinite(z) || z === 0) return "—";
  return `${z >= 0 ? "+" : ""}${z.toFixed(1)}`;
}

function fmtStat(val: number | null | undefined, dec = 0): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  if (dec === 3) return val.toFixed(3).replace(/^0(?=\.)/, "");
  return val.toFixed(dec);
}

export const DepthChartsPage: React.FC<Props> = ({
  source,
  draftId,
  dataVersion,
  initialTeam,
  compareIds,
  onToggleCompare,
  onSelectPlayer,
  onDataChanged,
  taggedMap,
  onQuickTag,
}) => {
  const [data, setData] = useState<DepthChartsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [subTab, setSubTab] = useState<"teams" | "closers" | "il">("teams");
  const [selectedTeam, setSelectedTeam] = useState<string>(initialTeam || "NYY");
  const [search, setSearch] = useState("");
  const [hideDrafted, setHideDrafted] = useState(false);

  // Sync & Uploader state
  const [syncingRosters, setSyncingRosters] = useState(false);
  const [syncResult, setSyncResult] = useState<RosterSyncResponse | null>(null);
  const [syncingSpring, setSyncingSpring] = useState(false);
  const [springResult, setSpringResult] = useState<SpringSyncResponse | null>(null);
  const [showUploader, setShowUploader] = useState(false);
  const [uploadTeam, setUploadTeam] = useState("AUTO");
  const [pastedText, setPastedText] = useState("");
  const [importingRr, setImportingRr] = useState(false);
  const [importResult, setImportResult] = useState<RosterResourceImportResponse | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  // IL Tracker filters
  const [ilTierFilter, setIlTierFilter] = useState<string>("ALL");
  const [ilTeamFilter, setIlTeamFilter] = useState<string>("ALL");

  useEffect(() => {
    if (initialTeam) {
      setSelectedTeam(initialTeam.toUpperCase());
      setSubTab("teams");
    }
  }, [initialTeam]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    baseballApi
      .getDepthCharts(source, draftId)
      .then((res) => {
        if (cancelled) return;
        setData(res);
        if (res.teams.length > 0 && !res.teams.some((t) => t.team === selectedTeam)) {
          const withPlayers = res.teams.find((t) => t.total_players > 0);
          setSelectedTeam((withPlayers ?? res.teams[0]).team);
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load depth charts");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [source, draftId, dataVersion]);

  const handleSyncRosters = async () => {
    setSyncingRosters(true);
    setError(null);
    setSyncResult(null);
    try {
      const res = await baseballApi.syncRosters();
      setSyncResult(res);
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "MLB roster sync failed");
    } finally {
      setSyncingRosters(false);
    }
  };

  const handleSyncSpring = async () => {
    setSyncingSpring(true);
    setError(null);
    setSpringResult(null);
    try {
      const res = await baseballApi.syncSpringStats();
      setSpringResult(res);
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Spring Training stats sync failed");
    } finally {
      setSyncingSpring(false);
    }
  };

  const handleUploadFile = async (file: File) => {
    setImportingRr(true);
    setError(null);
    setImportResult(null);
    try {
      const res = await baseballApi.importRosterResource({
        file,
        team: uploadTeam,
      });
      setImportResult(res);
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "RosterResource CSV import failed");
    } finally {
      setImportingRr(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const handleImportPaste = async () => {
    if (!pastedText.trim()) return;
    setImportingRr(true);
    setError(null);
    setImportResult(null);
    try {
      const res = await baseballApi.importRosterResource({
        pasted_text: pastedText,
        team: uploadTeam,
      });
      setImportResult(res);
      setPastedText("");
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "RosterResource paste import failed");
    } finally {
      setImportingRr(false);
    }
  };

  const teamsByDivision = useMemo(() => {
    const grouped: Record<string, TeamDepthChart[]> = {};
    for (const div of DIVISION_ORDER) grouped[div] = [];
    for (const t of data?.teams ?? []) {
      if (!grouped[t.division]) grouped[t.division] = [];
      grouped[t.division].push(t);
    }
    return grouped;
  }, [data]);

  const currentTeamChart = useMemo(
    () => (data?.teams ?? []).find((t) => t.team === selectedTeam) ?? data?.teams?.[0] ?? null,
    [data, selectedTeam]
  );

  const filterPlayerList = (list: DepthChartPlayer[]): DepthChartPlayer[] => {
    const q = search.trim().toLowerCase();
    return list.filter((p) => {
      if (hideDrafted && p.draft_status !== "available") return false;
      if (q) {
        return (
          p.name.toLowerCase().includes(q) ||
          p.team.toLowerCase().includes(q) ||
          p.positions.toLowerCase().includes(q) ||
          (p.derived_role || "").toLowerCase().includes(q) ||
          (p.roster_status || "").toLowerCase().includes(q)
        );
      }
      return true;
    });
  };

  const filteredIlPlayers = useMemo(() => {
    const base = filterPlayerList(data?.all_il_players ?? []);
    return base.filter((p) => {
      if (ilTierFilter !== "ALL" && p.roster_status.toUpperCase() !== ilTierFilter) return false;
      if (ilTeamFilter !== "ALL" && p.team.toUpperCase() !== ilTeamFilter) return false;
      return true;
    });
  }, [data, search, hideDrafted, ilTierFilter, ilTeamFilter]);

  const filteredTeamsForClosers = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (data?.teams ?? []).filter((t) => {
      if (!q) return true;
      return (
        t.team.toLowerCase().includes(q) ||
        t.team_name.toLowerCase().includes(q) ||
        t.bullpen.some((p) => p.name.toLowerCase().includes(q))
      );
    });
  }, [data, search]);

  const renderPlayerRow = (p: DepthChartPlayer, kind: "bat" | "sp" | "rp" | "il") => {
    const isTaken = p.draft_status === "drafted";
    const isMine = p.draft_status === "my_team";
    const curTag = (taggedMap?.[p.player_id] ?? p.tag ?? "") as DraftTag;

    return (
      <div
        key={`${kind}-${p.player_id}`}
        onClick={() => onSelectPlayer(p.player_id)}
        className={`flex items-center justify-between gap-2 px-3 py-2 rounded-lg border cursor-pointer transition ${
          isMine
            ? "bg-emerald-500/10 border-emerald-500/35 hover:bg-emerald-500/15"
            : isTaken
            ? "bg-rose-500/[0.05] border-slate-800/70 opacity-65 hover:bg-rose-500/10"
            : "bg-slate-950/60 border-slate-800/80 hover:border-slate-700 hover:bg-slate-900/70"
        }`}
      >
        <div className="min-w-0 flex-1 space-y-0.5">
          <div className="flex items-center gap-1.5 flex-wrap">
            <span className="text-[10px] font-bold text-slate-400 tabular-nums w-8 shrink-0">
              {p.overall_rank > 0 ? `#${p.overall_rank}` : "—"}
            </span>
            <span
              className={`text-xs font-semibold truncate ${
                isTaken ? "line-through text-slate-400" : "text-slate-100"
              }`}
            >
              {p.name}
            </span>
            <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-[10px] text-slate-300">
              {p.depth_pos || p.positions || p.primary_pos}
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
            {p.breakout_signal && p.breakout_score !== null && p.breakout_score !== undefined && (
              <BreakoutBadge
                signal={p.breakout_signal}
                score={p.breakout_score}
                compact
              />
            )}
            <ExposureBadge
              exposureCount={p.exposure_count}
              totalDrafts={p.exposure_total_drafts}
              exposurePct={p.exposure_pct}
              ownedDraftNames={p.owned_draft_names}
            />
            {isMine && (
              <span className="px-1.5 py-0.5 rounded bg-emerald-500/20 text-[9px] font-bold uppercase text-emerald-300">
                MY TEAM
              </span>
            )}
            {isTaken && (
              <span className="px-1.5 py-0.5 rounded bg-rose-500/15 text-[9px] font-bold uppercase text-rose-300">
                TAKEN
              </span>
            )}
          </div>
          {p.platoon_note && (
            <div className="text-[10px] text-amber-300/85 pl-9 truncate">
              {p.platoon_note}
            </div>
          )}
        </div>

        <div className="flex items-center gap-3 shrink-0 text-[11px] tabular-nums">
          {kind === "bat" && (
            <span className="text-slate-400 hidden sm:inline">
              {fmtStat(p.proj_pa)} PA · {fmtStat(p.proj_hr)} HR · {fmtStat(p.proj_sb)} SB ·{" "}
              <span className="text-slate-300">{fmtStat(p.proj_avg, 3)}</span>
            </span>
          )}
          {kind === "sp" && (
            <span className="text-slate-400 hidden sm:inline">
              {fmtStat(p.proj_gs)} GS · {fmtStat(p.proj_ip)} IP ·{" "}
              <span className="text-slate-300">{fmtStat(p.proj_era, 2)}</span> ERA
            </span>
          )}
          {kind === "rp" && (
            <span className="text-slate-400 hidden sm:inline">
              <span className="text-emerald-300 font-semibold">{fmtStat(p.proj_sv)} SV</span> ·{" "}
              {fmtStat(p.proj_hld)} HLD · {fmtStat(p.proj_era, 2)} ERA
            </span>
          )}
          {kind === "il" && (
            <span className="text-slate-400 hidden sm:inline">
              {p.adp ? `ADP ${p.adp.toFixed(1)}` : "Unranked"}
            </span>
          )}
          <span
            className={`font-bold w-11 text-right ${
              p.total_z >= 3
                ? "text-emerald-300"
                : p.total_z > 0
                ? "text-cyan-300"
                : "text-slate-400"
            }`}
          >
            {fmtZ(p.total_z)}Z
          </span>
          {onToggleCompare && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onToggleCompare(p.player_id);
              }}
              title="Add/remove from Compare"
              className={`p-1 rounded border transition ${
                compareIds?.includes(p.player_id)
                  ? "bg-amber-500/20 border-amber-400 text-amber-200"
                  : "bg-slate-900 border-slate-800 text-slate-400 hover:text-amber-300"
              }`}
            >
              <GitCompare className="w-3.5 h-3.5" />
            </button>
          )}
          {onQuickTag && (
            <div onClick={(e) => e.stopPropagation()}>
              <TagPillButton
                tag={curTag}
                onChangeTag={(nextTag) => onQuickTag(p.player_id, nextTag)}
              />
            </div>
          )}
        </div>
      </div>
    );
  };

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <Users className="w-5 h-5 text-amber-400" />
          <div>
            <h1 className="text-xl font-bold text-slate-100">MLB Depth Charts &amp; Roster Monitor</h1>
            <p className="text-xs text-slate-400">
              Live MLB 40-man + IL status paired with projection-derived rotation/closer roles &amp; FanGraphs RosterResource uploads
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setShowUploader((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border text-xs font-semibold transition ${
              showUploader
                ? "bg-amber-500/20 border-amber-400/50 text-amber-200"
                : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-200"
            }`}
          >
            <FileUp className="w-3.5 h-3.5 text-amber-400" />
            Import RosterResource
          </button>

          <button
            type="button"
            disabled={syncingSpring}
            onClick={() => void handleSyncSpring()}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-amber-500/40 text-amber-300 text-xs font-semibold disabled:opacity-50"
            title="Sync free Spring Training batting & pitching stats from MLB Stats API"
          >
            {syncingSpring ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <RefreshCw className="w-3.5 h-3.5" />
            )}
            {syncingSpring ? "Syncing Spring..." : "Sync Spring"}
          </button>

          <button
            type="button"
            disabled={syncingRosters}
            onClick={() => void handleSyncRosters()}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold disabled:opacity-50"
          >
            {syncingRosters ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <RefreshCw className="w-3.5 h-3.5" />
            )}
            {syncingRosters ? "Syncing 30 Teams..." : "Sync MLB Rosters & IL"}
          </button>
        </div>
      </div>

      {/* KPI Strip */}
      {data && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-400">Synced Teams</div>
            <div className="text-lg font-bold text-slate-100 tabular-nums">
              {data.synced_teams_count} <span className="text-xs font-normal text-slate-500">/ 30</span>
            </div>
          </div>
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-400">Injured List (IL / Susp)</div>
            <div className="text-lg font-bold text-rose-300 tabular-nums">{data.total_il_players}</div>
          </div>
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-400">Closer Committees</div>
            <div className="text-lg font-bold text-amber-300 tabular-nums">{data.closer_committee_count}</div>
          </div>
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-400">Last Roster Sync</div>
            <div className="text-xs font-semibold text-slate-200 mt-1 truncate">
              {data.roster_last_synced
                ? new Date(data.roster_last_synced).toLocaleString()
                : "Not synced yet"}
            </div>
          </div>
        </div>
      )}

      {/* Alerts */}
      {error && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          {error}
        </div>
      )}
      {syncResult && (
        <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/35 text-xs text-emerald-300 flex flex-wrap items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>
            Synced {syncResult.teams_synced} MLB teams · {syncResult.players_matched} matched ·{" "}
            {syncResult.players_created} added · {syncResult.il_count} players on IL/Suspended.
          </span>
        </div>
      )}
      {springResult && (
        <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/35 text-xs text-amber-200 flex flex-wrap items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0 text-amber-300" />
          <span>
            Synced {springResult.season} Spring Training stats · {springResult.batters_synced} batters &amp;{" "}
            {springResult.pitchers_synced} pitchers matched ({springResult.batters_synced + springResult.pitchers_synced} total).
          </span>
        </div>
      )}
      {importResult && (
        <div className="p-3 rounded-xl bg-cyan-500/10 border border-cyan-500/35 text-xs text-cyan-200 space-y-1">
          <div className="flex items-center gap-2 font-semibold">
            <CheckCircle2 className="w-4 h-4 shrink-0 text-cyan-300" />
            Imported {importResult.imported_rows} RosterResource rows ({importResult.matched_existing} matched,{" "}
            {importResult.created_players} new players
            {importResult.teams_touched.length > 0
              ? ` · Teams: ${importResult.teams_touched.join(", ")}`
              : ""}
            ).
          </div>
          {importResult.warnings.length > 0 && (
            <div className="text-[11px] text-amber-300">{importResult.warnings.join(" | ")}</div>
          )}
        </div>
      )}

      {/* Collapsible FanGraphs RosterResource Uploader */}
      {showUploader && (
        <div className="bg-[#0d1424] border border-amber-500/30 rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold text-amber-300 flex items-center gap-1.5">
                <ClipboardPaste className="w-4 h-4" />
                FanGraphs RosterResource Uploader (CSV / TSV or Direct Paste)
              </h2>
              <p className="text-[11px] text-slate-400">
                Supports CSV/TSV with columns like{" "}
                <code className="text-slate-300">Name, Team, Pos, BO, Role, Status, Platoon, Note</code> OR direct
                team-page line pastes like <code className="text-slate-300">1. Shohei Ohtani DH</code>,{" "}
                <code className="text-slate-300">CL: Tanner Scott</code>,{" "}
                <code className="text-slate-300">IL-60: Gavin Stone</code>.
              </p>
            </div>
            <div className="flex items-center gap-2 text-xs">
              <select
                value={uploadTeam}
                onChange={(e) => setUploadTeam(e.target.value)}
                className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
              >
                <option value="AUTO">Team: Auto-Detect from CSV</option>
                {(data?.teams ?? []).map((t) => (
                  <option key={t.team} value={t.team}>
                    {t.team} — {t.team_name}
                  </option>
                ))}
              </select>
              <label className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-600 text-slate-100 font-semibold cursor-pointer">
                <FileUp className="w-3.5 h-3.5 text-amber-400" />
                Upload CSV/TSV
                <input
                  ref={fileRef}
                  type="file"
                  accept=".csv,.tsv,.txt"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) void handleUploadFile(f);
                  }}
                />
              </label>
            </div>
          </div>

          <textarea
            value={pastedText}
            onChange={(e) => setPastedText(e.target.value)}
            rows={4}
            placeholder={
              "Paste RosterResource CSV/TSV table or team lines here...\nExample:\nName,Team,Pos,BO,Role,Status,Platoon\nShohei Ohtani,LAD,DH,1,START,ACT,\nTanner Scott,LAD,RP,,CL,ACT,Closer\nGavin Stone,LAD,SP,,SP,IL-60,Out for season (shoulder)"
            }
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 font-mono placeholder:text-slate-600 focus:outline-none focus:border-amber-400"
          />

          <div className="flex justify-end">
            <button
              type="button"
              disabled={importingRr || !pastedText.trim()}
              onClick={() => void handleImportPaste()}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold disabled:opacity-40"
            >
              {importingRr ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <CheckCircle2 className="w-3.5 h-3.5" />}
              Import Pasted RosterResource
            </button>
          </div>
        </div>
      )}

      {/* Sub-tabs + Global Search */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 flex flex-wrap items-center justify-between gap-3 text-xs">
        <div className="flex items-center gap-1 bg-slate-950 border border-slate-800 rounded-lg p-1">
          {[
            { id: "teams", label: "30-Team Depth Charts" },
            { id: "closers", label: "Closer Grid" },
            { id: "il", label: `IL & Injury Tracker (${data?.total_il_players ?? 0})` },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setSubTab(tab.id as "teams" | "closers" | "il")}
              className={`px-3 py-1.5 rounded-md font-semibold transition ${
                subTab === tab.id
                  ? "bg-amber-500 text-slate-950"
                  : "text-slate-400 hover:text-slate-100"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-3 flex-1 justify-end">
          <label className="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={hideDrafted}
              onChange={(e) => setHideDrafted(e.target.checked)}
              className="accent-amber-400"
            />
            Hide Drafted
          </label>
          <div className="relative min-w-[210px] max-w-xs w-full">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search player, team, role..."
              className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-amber-400"
            />
          </div>
        </div>
      </div>

      {loading && !data ? (
        <div className="py-16 text-center text-sm text-slate-400">Loading MLB depth charts...</div>
      ) : subTab === "teams" ? (
        <div className="space-y-4">
          {/* 6-Division Team Picker */}
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
            {DIVISION_ORDER.map((div) => (
              <div
                key={div}
                className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 space-y-2"
              >
                <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                  {div}
                </div>
                <div className="grid grid-cols-5 gap-1.5">
                  {(teamsByDivision[div] ?? []).map((t) => {
                    const active = currentTeamChart?.team === t.team;
                    const isComm = t.closer_summary.startsWith("Committee");
                    return (
                      <button
                        key={t.team}
                        type="button"
                        onClick={() => setSelectedTeam(t.team)}
                        title={`${t.team_name} · ${t.closer_summary} · ${t.il_count} IL`}
                        className={`px-1.5 py-1.5 rounded-lg border text-center transition ${
                          active
                            ? "bg-amber-500/20 border-amber-400 text-amber-200"
                            : "bg-slate-950/70 border-slate-800 text-slate-300 hover:border-slate-600"
                        }`}
                      >
                        <div className="text-xs font-bold">{t.team}</div>
                        <div className="flex items-center justify-center gap-1 mt-0.5 text-[9px] tabular-nums">
                          <span
                            className={`w-1.5 h-1.5 rounded-full ${
                              isComm ? "bg-amber-400" : "bg-emerald-400"
                            }`}
                          />
                          <span className={t.il_count > 0 ? "text-rose-300" : "text-slate-500"}>
                            {t.il_count} IL
                          </span>
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>

          {/* Selected Team Depth Chart */}
          {currentTeamChart && (
            <div className="space-y-4">
              <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="px-2 py-0.5 rounded bg-amber-500/20 border border-amber-400/40 text-xs font-bold text-amber-300">
                      {currentTeamChart.team}
                    </span>
                    <h2 className="text-base font-bold text-slate-100">
                      {currentTeamChart.team_name}
                    </h2>
                    <span className="text-xs text-slate-400">({currentTeamChart.division})</span>
                    {currentTeamChart.park_factor && (
                      <span
                        className={`px-2 py-0.5 rounded border text-[11px] font-semibold tabular-nums ${
                          currentTeamChart.park_factor.tier === "hitter"
                            ? "bg-amber-500/15 border-amber-500/40 text-amber-200"
                            : currentTeamChart.park_factor.tier === "pitcher"
                            ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-200"
                            : "bg-slate-900 border-slate-700 text-slate-300"
                        }`}
                        title={`${currentTeamChart.park_factor.label} · Overall ${currentTeamChart.park_factor.overall} · HR ${currentTeamChart.park_factor.hr} · Runs ${currentTeamChart.park_factor.runs}`}
                      >
                        Park {currentTeamChart.park_factor.overall} · HR {currentTeamChart.park_factor.hr} ·{" "}
                        {currentTeamChart.park_factor.label}
                      </span>
                    )}
                  </div>
                  <div className="text-xs text-slate-400 mt-0.5">{currentTeamChart.closer_summary}</div>
                </div>
                <div className="text-xs text-slate-400 tabular-nums">
                  {currentTeamChart.total_players} players tracked ·{" "}
                  <span className="text-rose-300 font-semibold">{currentTeamChart.il_count} IL</span>
                </div>
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-start">
                {/* Left Column: Lineup + Bench */}
                <div className="space-y-4">
                  <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5">
                    <div className="flex items-center justify-between">
                      <h3 className="text-xs font-bold uppercase tracking-wider text-amber-300">
                        Projected Starting Lineup ({filterPlayerList(currentTeamChart.lineup).length})
                      </h3>
                      <span className="text-[10px] text-slate-500">Order / PA + Rank</span>
                    </div>
                    <div className="space-y-1.5">
                      {filterPlayerList(currentTeamChart.lineup).length === 0 ? (
                        <div className="text-xs text-slate-500 py-3">No healthy hitters matched.</div>
                      ) : (
                        filterPlayerList(currentTeamChart.lineup).map((p) => renderPlayerRow(p, "bat"))
                      )}
                    </div>
                  </div>

                  <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                      Bench &amp; Position Depth ({filterPlayerList(currentTeamChart.bench).length})
                    </h3>
                    <div className="space-y-1.5 max-h-[340px] overflow-y-auto pr-1">
                      {filterPlayerList(currentTeamChart.bench).length === 0 ? (
                        <div className="text-xs text-slate-500 py-2">No bench hitters.</div>
                      ) : (
                        filterPlayerList(currentTeamChart.bench).map((p) => renderPlayerRow(p, "bat"))
                      )}
                    </div>
                  </div>
                </div>

                {/* Right Column: Rotation + Bullpen + IL/Minors */}
                <div className="space-y-4">
                  <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-indigo-300">
                      Starting Rotation ({filterPlayerList(currentTeamChart.rotation).length})
                    </h3>
                    <div className="space-y-1.5">
                      {filterPlayerList(currentTeamChart.rotation).length === 0 ? (
                        <div className="text-xs text-slate-500 py-3">No healthy starters matched.</div>
                      ) : (
                        filterPlayerList(currentTeamChart.rotation).map((p) => renderPlayerRow(p, "sp"))
                      )}
                    </div>
                  </div>

                  <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-emerald-300">
                      Bullpen &amp; Closer Hierarchy ({filterPlayerList(currentTeamChart.bullpen).length})
                    </h3>
                    <div className="space-y-1.5 max-h-[300px] overflow-y-auto pr-1">
                      {filterPlayerList(currentTeamChart.bullpen).length === 0 ? (
                        <div className="text-xs text-slate-500 py-2">No bullpen arms matched.</div>
                      ) : (
                        filterPlayerList(currentTeamChart.bullpen).map((p) => renderPlayerRow(p, "rp"))
                      )}
                    </div>
                  </div>

                  <div className="bg-[#0d1424] border border-rose-500/25 rounded-xl p-4 space-y-2.5">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-rose-300 flex items-center gap-1.5">
                      <ShieldAlert className="w-3.5 h-3.5" />
                      Injured List ({filterPlayerList(currentTeamChart.injured_list).length})
                    </h3>
                    <div className="space-y-1.5">
                      {filterPlayerList(currentTeamChart.injured_list).length === 0 ? (
                        <div className="text-xs text-slate-500 py-2">No players currently listed on IL.</div>
                      ) : (
                        filterPlayerList(currentTeamChart.injured_list).map((p) => renderPlayerRow(p, "il"))
                      )}
                    </div>

                    {filterPlayerList(currentTeamChart.minors_nri).length > 0 && (
                      <div className="pt-2 border-t border-slate-800 space-y-1.5">
                        <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                          Minors / Optioned / NRI ({filterPlayerList(currentTeamChart.minors_nri).length})
                        </div>
                        <div className="space-y-1.5 max-h-[220px] overflow-y-auto pr-1">
                          {filterPlayerList(currentTeamChart.minors_nri).map((p) => renderPlayerRow(p, "il"))}
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      ) : subTab === "closers" ? (
        /* Closer Grid across all 30 teams */
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          {filteredTeamsForClosers.map((t) => {
            const topRelievers = filterPlayerList(t.bullpen).slice(0, 4);
            const isComm = t.closer_summary.startsWith("Committee");
            return (
              <div
                key={t.team}
                className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 space-y-2"
              >
                <div className="flex items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedTeam(t.team);
                      setSubTab("teams");
                    }}
                    className="flex items-center gap-2 text-left hover:text-amber-300"
                  >
                    <span className="px-1.5 py-0.5 rounded bg-slate-800 text-xs font-bold text-amber-300">
                      {t.team}
                    </span>
                    <span className="text-xs font-semibold text-slate-100">{t.team_name}</span>
                  </button>
                  <span
                    className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${
                      isComm
                        ? "bg-amber-500/20 text-amber-300"
                        : "bg-emerald-500/15 text-emerald-300"
                    }`}
                  >
                    {isComm ? "Committee" : "Closer"}
                  </span>
                </div>
                <div className="space-y-1">
                  {topRelievers.length === 0 ? (
                    <div className="text-[11px] text-slate-500 py-2">No reliever projections yet.</div>
                  ) : (
                    topRelievers.map((rp) => (
                      <div
                        key={rp.player_id}
                        onClick={() => onSelectPlayer(rp.player_id)}
                        className={`flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg border cursor-pointer text-xs ${
                          rp.draft_status === "my_team"
                            ? "bg-emerald-500/10 border-emerald-500/35"
                            : rp.draft_status === "drafted"
                            ? "bg-rose-500/[0.05] border-slate-800 opacity-60"
                            : "bg-slate-950/60 border-slate-800 hover:border-slate-700"
                        }`}
                      >
                        <div className="flex items-center gap-1.5 min-w-0">
                          <RosterBadge
                            rosterStatus={rp.roster_status}
                            derivedRole={rp.derived_role}
                            platoonNote={rp.platoon_note}
                          />
                          <span
                            className={`truncate font-medium ${
                              rp.draft_status === "drafted" ? "line-through text-slate-400" : "text-slate-100"
                            }`}
                          >
                            {rp.name}
                          </span>
                        </div>
                        <div className="flex items-center gap-2 shrink-0 tabular-nums text-[11px]">
                          <span className="text-emerald-300 font-semibold">{fmtStat(rp.proj_sv)} SV</span>
                          <span className="text-slate-400">{rp.adp ? `ADP ${Math.round(rp.adp)}` : "—"}</span>
                          {onQuickTag && (
                            <div onClick={(e) => e.stopPropagation()}>
                              <TagPillButton
                                tag={(taggedMap?.[rp.player_id] ?? rp.tag ?? "") as DraftTag}
                                onChangeTag={(nextTag) => onQuickTag(rp.player_id, nextTag)}
                              />
                            </div>
                          )}
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        /* IL & Injury Tracker */
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
          <div className="p-3 border-b border-slate-800 flex flex-wrap items-center gap-3 text-xs">
            <span className="font-bold text-rose-300 flex items-center gap-1.5">
              <Activity className="w-3.5 h-3.5" />
              League-Wide Injured &amp; Restricted List
            </span>
            <select
              value={ilTierFilter}
              onChange={(e) => setIlTierFilter(e.target.value)}
              className="px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
            >
              <option value="ALL">All IL Tiers</option>
              <option value="IL-60">IL-60</option>
              <option value="IL-15">IL-15</option>
              <option value="IL-10">IL-10</option>
              <option value="IL-7">IL-7</option>
              <option value="SUSP">Suspended</option>
            </select>
            <select
              value={ilTeamFilter}
              onChange={(e) => setIlTeamFilter(e.target.value)}
              className="px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
            >
              <option value="ALL">All Teams</option>
              {(data?.teams ?? []).map((t) => (
                <option key={t.team} value={t.team}>
                  {t.team} ({t.il_count})
                </option>
              ))}
            </select>
          </div>
          <div className="p-3 space-y-1.5 max-h-[680px] overflow-y-auto">
            {filteredIlPlayers.length === 0 ? (
              <div className="py-10 text-center text-xs text-slate-500">
                No IL players match the current filters. Run Sync MLB Rosters &amp; IL or import RosterResource to populate live IL statuses.
              </div>
            ) : (
              filteredIlPlayers.map((p) => (
                <div key={p.player_id} className="flex items-center gap-2">
                  <span className="w-10 text-center px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-[10px] font-bold text-amber-300 shrink-0">
                    {p.team || "FA"}
                  </span>
                  <div className="flex-1 min-w-0">{renderPlayerRow(p, "il")}</div>
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
};
