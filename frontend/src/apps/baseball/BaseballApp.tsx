import React, { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { Bookmark, GitCompare, X } from "lucide-react";
import type { AppShellProps } from "../../core/types";
import { StandardAgentWorkspace } from "../../core/components/StandardAgentWorkspace";
import { baseballApi } from "./api";
import { DraftSwitcherBar } from "./components/DraftSwitcherBar";
import { PlayerCardDrawer } from "./components/PlayerCardDrawer";
import { PlayerCompareModal } from "./components/PlayerCompareModal";
import { ScratchPadDrawer } from "./components/ScratchPadDrawer";
import type { DraftTag } from "./components/TagPillButton";
import type { DraftSummary, ScratchPadResponse } from "./types";

const ACTIVE_DRAFT_STORAGE_KEY = "baseball_active_draft_id";

const PlayerRaterPage = React.lazy(() =>
  import("./pages/PlayerRaterPage").then((m) => ({ default: m.PlayerRaterPage }))
);
const ProjectionsLabPage = React.lazy(() =>
  import("./pages/ProjectionsLabPage").then((m) => ({ default: m.ProjectionsLabPage }))
);
const BreakoutRadarPage = React.lazy(() =>
  import("./pages/BreakoutRadarPage").then((m) => ({ default: m.BreakoutRadarPage }))
);
const DepthChartsPage = React.lazy(() =>
  import("./pages/DepthChartsPage").then((m) => ({ default: m.DepthChartsPage }))
);
const NewsVideoHubPage = React.lazy(() =>
  import("./pages/NewsVideoHubPage").then((m) => ({ default: m.NewsVideoHubPage }))
);
const DraftBoardPage = React.lazy(() =>
  import("./pages/DraftBoardPage").then((m) => ({ default: m.DraftBoardPage }))
);
const PortfolioExposurePage = React.lazy(() =>
  import("./pages/PortfolioExposurePage").then((m) => ({ default: m.PortfolioExposurePage }))
);
const ScratchPadPage = React.lazy(() =>
  import("./pages/ScratchPadPage").then((m) => ({ default: m.ScratchPadPage }))
);
const LeagueDataHubPage = React.lazy(() =>
  import("./pages/LeagueDataHubPage").then((m) => ({ default: m.LeagueDataHubPage }))
);

export const BaseballApp: React.FC<AppShellProps> = ({ activeTab, hash, onNavigateHash }) => {
  const [source, setSource] = useState("consensus");
  const [dataVersion, setDataVersion] = useState(0);
  const [selectedPlayerId, setSelectedPlayerId] = useState<number | null>(null);
  const [scratchPad, setScratchPad] = useState<ScratchPadResponse | null>(null);
  const [scratchOpen, setScratchOpen] = useState(false);
  const [compareIds, setCompareIds] = useState<number[]>([]);
  const [compareOpen, setCompareOpen] = useState(false);
  const [selectedDepthTeam, setSelectedDepthTeam] = useState<string | null>(null);
  const [dataHubTab, setDataHubTab] = useState<"projections" | "settings">(() =>
    hash.startsWith("#/baseball/settings") ? "settings" : "projections"
  );

  useEffect(() => {
    if (hash.startsWith("#/baseball/settings")) {
      setDataHubTab("settings");
    } else if (hash.startsWith("#/baseball/projections")) {
      setDataHubTab("projections");
    }
  }, [hash]);

  const [drafts, setDrafts] = useState<DraftSummary[]>([]);
  const [activeDraftId, setActiveDraftId] = useState<number | undefined>(() => {
    const saved = localStorage.getItem(ACTIVE_DRAFT_STORAGE_KEY);
    const parsed = saved ? Number(saved) : NaN;
    return Number.isFinite(parsed) && parsed > 0 ? parsed : undefined;
  });

  const triggerRefresh = useCallback(() => {
    setDataVersion((v) => v + 1);
  }, []);

  const handleSelectDraft = useCallback((id: number) => {
    setActiveDraftId(id);
    localStorage.setItem(ACTIVE_DRAFT_STORAGE_KEY, String(id));
  }, []);

  const handleCreateDraft = useCallback(
    async (payload: {
      name: string;
      draft_slot: number;
      entry_fee?: number | null;
      notes?: string;
    }) => {
      const created = await baseballApi.createDraft(payload);
      handleSelectDraft(created.id);
      triggerRefresh();
    },
    [handleSelectDraft, triggerRefresh]
  );

  useEffect(() => {
    let cancelled = false;
    baseballApi
      .getDrafts()
      .then((list) => {
        if (cancelled) return;
        setDrafts(list);
        if (list.length > 0) {
          const valid = activeDraftId && list.some((d) => d.id === activeDraftId);
          if (!valid) {
            const preferred = list.find((d) => d.status === "active") ?? list[0];
            setActiveDraftId(preferred.id);
            localStorage.setItem(ACTIVE_DRAFT_STORAGE_KEY, String(preferred.id));
          }
        }
      })
      .catch(() => {
        // Resilient if backend is still initializing
      });
    return () => {
      cancelled = true;
    };
  }, [dataVersion, activeDraftId]);

  useEffect(() => {
    let cancelled = false;
    baseballApi
      .getScratchPad(source, activeDraftId)
      .then((res) => {
        if (!cancelled) setScratchPad(res);
      })
      .catch(() => {
        // Scratch pad pill stays resilient if initial sync has not run yet
      });
    return () => {
      cancelled = true;
    };
  }, [source, activeDraftId, dataVersion]);

  const taggedMap = useMemo<Record<number, string>>(() => {
    const map: Record<number, string> = {};
    for (const item of scratchPad?.players ?? []) {
      map[item.player_id] = item.tag;
    }
    return map;
  }, [scratchPad]);

  const handleQuickTag = useCallback(
    async (playerId: number, nextTag: DraftTag) => {
      await baseballApi.updateDraftState(
        playerId,
        { tag: nextTag, auto_advance: false },
        source,
        activeDraftId
      );
      triggerRefresh();
    },
    [source, activeDraftId, triggerRefresh]
  );

  const handleToggleCompare = useCallback((playerId: number) => {
    setCompareIds((prev) => {
      if (prev.includes(playerId)) return prev.filter((id) => id !== playerId);
      if (prev.length >= 4) return [...prev.slice(1), playerId];
      return [...prev, playerId];
    });
  }, []);

  const handleOpenTeamDepthChart = useCallback(
    (team: string) => {
      const clean = (team || "").trim().toUpperCase();
      if (!clean) return;
      setSelectedDepthTeam(clean);
      onNavigateHash("#/baseball/depth-charts");
    },
    [onNavigateHash]
  );

  const showDraftSwitcher =
    drafts.length > 0 &&
    [
      "baseball_draft",
      "baseball_portfolio",
      "baseball_scratchpad",
      "baseball_rater",
      "baseball_radar",
    ].includes(activeTab);

  return (
    <main className="flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto">
      {showDraftSwitcher && (
        <DraftSwitcherBar
          drafts={drafts}
          activeDraftId={activeDraftId}
          onSelectDraft={handleSelectDraft}
          onCreateDraft={handleCreateDraft}
          onOpenPortfolio={() => onNavigateHash("#/baseball/portfolio")}
          isPortfolioActive={activeTab === "baseball_portfolio"}
        />
      )}

      <Suspense
        fallback={<div className="py-16 text-center text-sm text-slate-400">Loading view...</div>}
      >
        {activeTab === "baseball_rater" && (
          <PlayerRaterPage
            source={source}
            draftId={activeDraftId}
            onChangeSource={setSource}
            dataVersion={dataVersion}
            onSelectPlayer={setSelectedPlayerId}
            onDataChanged={triggerRefresh}
            onNavigateHash={onNavigateHash}
            onQuickTag={handleQuickTag}
            onOpenTeamDepthChart={handleOpenTeamDepthChart}
            compareIds={compareIds}
            onToggleCompare={handleToggleCompare}
          />
        )}

        {activeTab === "baseball_data_hub" && (
          <div className="space-y-4">
            <div className="inline-flex rounded-xl bg-[#0d1424] border border-slate-800 p-1 text-xs">
              <button
                type="button"
                onClick={() => {
                  setDataHubTab("projections");
                  onNavigateHash("#/baseball/projections");
                }}
                className={`px-3.5 py-1.5 rounded-lg font-semibold transition ${
                  dataHubTab === "projections"
                    ? "bg-amber-500/20 text-amber-300 border border-amber-500/35"
                    : "text-slate-400 hover:text-slate-200 border border-transparent"
                }`}
              >
                Projections &amp; Consensus
              </button>
              <button
                type="button"
                onClick={() => {
                  setDataHubTab("settings");
                  onNavigateHash("#/baseball/settings");
                }}
                className={`px-3.5 py-1.5 rounded-lg font-semibold transition ${
                  dataHubTab === "settings"
                    ? "bg-amber-500/20 text-amber-300 border border-amber-500/35"
                    : "text-slate-400 hover:text-slate-200 border border-transparent"
                }`}
              >
                MLB Sync &amp; League Rules
              </button>
            </div>

            {dataHubTab === "projections" ? (
              <ProjectionsLabPage
                dataVersion={dataVersion}
                onSelectPlayer={setSelectedPlayerId}
                onDataChanged={triggerRefresh}
                taggedMap={taggedMap}
                onQuickTag={handleQuickTag}
              />
            ) : (
              <LeagueDataHubPage
                dataVersion={dataVersion}
                onDataChanged={triggerRefresh}
              />
            )}
          </div>
        )}

        {activeTab === "baseball_radar" && (
          <BreakoutRadarPage
            dataVersion={dataVersion}
            draftId={activeDraftId}
            onSelectPlayer={setSelectedPlayerId}
            taggedMap={taggedMap}
            onQuickTag={handleQuickTag}
            onDataChanged={triggerRefresh}
            onOpenTeamDepthChart={handleOpenTeamDepthChart}
            compareIds={compareIds}
            onToggleCompare={handleToggleCompare}
          />
        )}

        {activeTab === "baseball_depth_charts" && (
          <DepthChartsPage
            source={source}
            draftId={activeDraftId}
            dataVersion={dataVersion}
            initialTeam={selectedDepthTeam}
            compareIds={compareIds}
            onToggleCompare={handleToggleCompare}
            onSelectPlayer={setSelectedPlayerId}
            onDataChanged={triggerRefresh}
            taggedMap={taggedMap}
            onQuickTag={handleQuickTag}
          />
        )}

        {activeTab === "baseball_media" && (
          <NewsVideoHubPage
            draftId={activeDraftId}
            dataVersion={dataVersion}
            onSelectPlayer={setSelectedPlayerId}
            taggedMap={taggedMap}
            onQuickTag={handleQuickTag}
          />
        )}

        {activeTab === "baseball_draft" && (
          <DraftBoardPage
            source={source}
            draftId={activeDraftId}
            dataVersion={dataVersion}
            onSelectPlayer={setSelectedPlayerId}
            onDataChanged={triggerRefresh}
            onQuickTag={handleQuickTag}
            onOpenScratchPad={() => onNavigateHash("#/baseball/scratchpad")}
            onOpenTeamDepthChart={handleOpenTeamDepthChart}
            compareIds={compareIds}
            onToggleCompare={handleToggleCompare}
          />
        )}

        {activeTab === "baseball_portfolio" && (
          <PortfolioExposurePage
            source={source}
            dataVersion={dataVersion}
            activeDraftId={activeDraftId}
            onSelectDraftAndOpen={(id) => {
              handleSelectDraft(id);
              onNavigateHash("#/baseball/draft");
            }}
            onSelectPlayer={setSelectedPlayerId}
            onDataChanged={triggerRefresh}
            onQuickTag={handleQuickTag}
            onCreateDraft={handleCreateDraft}
          />
        )}

        {activeTab === "baseball_scratchpad" && (
          <ScratchPadPage
            scratchPad={scratchPad}
            source={source}
            draftId={activeDraftId}
            onSelectPlayer={setSelectedPlayerId}
            onDataChanged={triggerRefresh}
          />
        )}

        {activeTab === "baseball_agent" && (
          <StandardAgentWorkspace
            appId="baseball"
            context={activeDraftId != null ? { draft_id: activeDraftId } : undefined}
            contextLabel={activeDraftId != null ? `Active Draft #${activeDraftId} (${source})` : undefined}
            onNavigateHash={onNavigateHash}
            onDataMutated={triggerRefresh}
          />
        )}
      </Suspense>

      {activeTab !== "baseball_scratchpad" && (
        <button
          type="button"
          onClick={() => setScratchOpen(true)}
          className="fixed bottom-5 right-5 z-30 inline-flex items-center gap-2 px-3.5 py-2.5 rounded-full bg-[#0d1424]/95 hover:bg-slate-800 border border-amber-500/40 text-amber-300 shadow-xl shadow-black/50 backdrop-blur text-xs font-bold transition-transform hover:scale-[1.02]"
          title="Open Draft Scratch Pad drawer"
        >
          <Bookmark className="w-4 h-4 text-amber-400" />
          <span>Scratch Pad</span>
          <span className="px-1.5 py-0.5 rounded-full bg-amber-500/20 text-amber-200 text-[11px] tabular-nums">
            {scratchPad?.total_tagged ?? 0}
          </span>
        </button>
      )}

      <ScratchPadDrawer
        open={scratchOpen}
        scratchPad={scratchPad}
        source={source}
        draftId={activeDraftId}
        onClose={() => setScratchOpen(false)}
        onSelectPlayer={setSelectedPlayerId}
        onOpenFullPage={() => {
          setScratchOpen(false);
          onNavigateHash("#/baseball/scratchpad");
        }}
        onDataChanged={triggerRefresh}
      />

      {compareIds.length > 0 && (
        <div className="fixed bottom-5 left-5 z-30 inline-flex items-center gap-1.5 px-3 py-2 rounded-full bg-[#0d1424]/95 border border-cyan-500/45 shadow-xl shadow-black/50 backdrop-blur text-xs">
          <button
            type="button"
            onClick={() => setCompareOpen(true)}
            className="inline-flex items-center gap-2 font-bold text-cyan-200 hover:text-cyan-100"
          >
            <GitCompare className="w-4 h-4 text-cyan-400" />
            <span>Compare</span>
            <span className="px-1.5 py-0.5 rounded-full bg-cyan-500/20 text-cyan-200 text-[11px] tabular-nums">
              {compareIds.length}/4
            </span>
          </button>
          <button
            type="button"
            onClick={() => setCompareIds([])}
            className="p-1 rounded-full text-slate-400 hover:text-slate-100 hover:bg-slate-800"
            title="Clear comparison list"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      <PlayerCompareModal
        open={compareOpen}
        playerIds={compareIds}
        source={source}
        draftId={activeDraftId}
        onClose={() => setCompareOpen(false)}
        onRemovePlayer={(pid) => setCompareIds((prev) => prev.filter((id) => id !== pid))}
        onSelectPlayer={(pid) => {
          setCompareOpen(false);
          setSelectedPlayerId(pid);
        }}
        onQuickTag={handleQuickTag}
        onOpenTeamDepthChart={(team) => {
          setCompareOpen(false);
          handleOpenTeamDepthChart(team);
        }}
      />

      <PlayerCardDrawer
        playerId={selectedPlayerId}
        source={source}
        draftId={activeDraftId}
        onClose={() => setSelectedPlayerId(null)}
        onUpdated={triggerRefresh}
        onOpenTeamDepthChart={(team) => {
          setSelectedPlayerId(null);
          handleOpenTeamDepthChart(team);
        }}
        isCompared={selectedPlayerId !== null && compareIds.includes(selectedPlayerId)}
        onToggleCompare={handleToggleCompare}
      />
    </main>
  );
};
