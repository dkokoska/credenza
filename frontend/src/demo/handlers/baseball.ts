import type {
  BaseballLeagueSettings,
  BaseballNewsResponse,
  BaseballYouTubeFeedResponse,
  BreakoutRadarResponse,
  ConsensusSummaryResponse,
  DepthChartsResponse,
  DraftBoardResponse,
  DraftSummary,
  PlayerAiScoutResponse,
  PlayerDetailResponse,
  PlayerRaterResponse,
  PlayerRaterRow,
  PortfolioExposureResponse,
  RadarCandidate,
  ScratchPadResponse,
} from "../../apps/baseball/types";
import {
  type DemoParsedRequest,
  loadSlice,
  nowIso,
  saveSlice,
} from "../demoStore";

interface BaseballDemoState {
  settings: BaseballLeagueSettings;
  drafts: DraftSummary[];
  activeDraftId: number;
  players: PlayerRaterRow[];
}

function makePlayer(
  id: number,
  name: string,
  team: string,
  positions: string,
  player_type: "batter" | "pitcher",
  dollars: number,
  adp: number,
  stats: Record<string, number>,
  tag: "" | "target" | "sleeper" | "avoid" = ""
): PlayerRaterRow {
  const primary_pos = positions.split(",")[0].trim();
  return {
    player_id: id,
    name,
    team,
    positions,
    primary_pos,
    player_type,
    age: 26 + (id % 5),
    adp,
    overall_rank: id,
    pos_rank: Math.ceil(id / 3),
    dollars,
    total_z: Number((dollars / 5.2).toFixed(2)),
    var_z: Number(((dollars - 10) / 5.2).toFixed(2)),
    adp_surplus: Number((id % 2 === 0 ? 4.2 : -1.4).toFixed(1)),
    stats,
    z_by_cat: player_type === "batter" ? { R: 1.5, HR: 1.8, RBI: 1.4, SB: 0.9, AVG: 1.1 } : { W: 1.3, SV: 0.4, K: 1.9, ERA: 1.4, WHIP: 1.5 },
    m_by_cat: {},
    statcast: player_type === "batter" ? { ev_mean: 92.4, barrel_pct: 14.2, xba: 0.289 } : { k_pct: 29.5, csw_pct: 31.2, xera: 3.12 },
    draft_status: "available",
    roster_slot: "",
    tag,
    notes: "",
    breakout_score: 68 + (id % 25),
    breakout_signal: id % 3 === 0 ? "Buy Low" : "Neutral",
    breakout_reasons: ["Hard-hit rate trending +3.4% above league baseline"],
  };
}

function buildInitialBaseballState(): BaseballDemoState {
  const now = nowIso();
  const settings: BaseballLeagueSettings = {
    name: "Credenza 12-Team 5×5 Roto (Demo)",
    num_teams: 12,
    draft_type: "snake",
    draft_rounds: 23,
    draft_slot: 4,
    current_pick: 1,
    min_ip: 1000,
    bench_slots: 6,
    budget: 260,
    hitter_budget_pct: 68,
    roster_slots: { C: 2, "1B": 1, "2B": 1, "3B": 1, SS: 1, OF: 5, CI: 1, MI: 1, UTIL: 1, P: 9 },
    hitting_categories: ["R", "HR", "RBI", "SB", "AVG"],
    pitching_categories: ["W", "SV", "K", "ERA", "WHIP"],
    consensus_weights: { Steamer: 0.5, ZiPS: 0.5 },
    active_season: 2026,
    updated_at: now,
  };

  const players: PlayerRaterRow[] = [
    makePlayer(1, "Shohei Ohtani", "LAD", "UTIL,DH", "batter", 46, 1, { PA: 680, R: 118, HR: 46, RBI: 112, SB: 32, AVG: 0.296 }, "target"),
    makePlayer(2, "Bobby Witt Jr.", "KC", "SS", "batter", 44, 2, { PA: 695, R: 115, HR: 34, RBI: 102, SB: 36, AVG: 0.308 }, "target"),
    makePlayer(3, "Aaron Judge", "NYY", "OF", "batter", 42, 3, { PA: 660, R: 112, HR: 50, RBI: 120, SB: 6, AVG: 0.289 }),
    makePlayer(4, "Juan Soto", "NYM", "OF", "batter", 39, 5, { PA: 690, R: 116, HR: 38, RBI: 106, SB: 10, AVG: 0.291 }),
    makePlayer(5, "Elly De La Cruz", "CIN", "SS", "batter", 36, 7, { PA: 675, R: 102, HR: 28, RBI: 82, SB: 54, AVG: 0.261 }, "sleeper"),
    makePlayer(6, "Tarik Skubal", "DET", "SP", "pitcher", 34, 9, { IP: 192, W: 16, SV: 0, K: 228, ERA: 2.74, WHIP: 0.98 }, "target"),
    makePlayer(7, "Paul Skenes", "PIT", "SP", "pitcher", 32, 11, { IP: 185, W: 14, SV: 0, K: 230, ERA: 2.82, WHIP: 1.01 }),
    makePlayer(8, "Gunnar Henderson", "BAL", "SS", "batter", 33, 10, { PA: 685, R: 108, HR: 34, RBI: 96, SB: 20, AVG: 0.278 }),
    makePlayer(9, "Corbin Carroll", "ARI", "OF", "batter", 29, 16, { PA: 670, R: 104, HR: 25, RBI: 78, SB: 38, AVG: 0.268 }, "sleeper"),
    makePlayer(10, "Jarren Duran", "BOS", "OF", "batter", 27, 22, { PA: 680, R: 101, HR: 21, RBI: 76, SB: 34, AVG: 0.279 }, "target"),
    makePlayer(11, "Garrett Crochet", "BOS", "SP", "pitcher", 26, 26, { IP: 178, W: 13, SV: 0, K: 224, ERA: 3.12, WHIP: 1.05 }, "target"),
    makePlayer(12, "Emmanuel Clase", "CLE", "RP", "pitcher", 21, 44, { IP: 72, W: 4, SV: 40, K: 74, ERA: 1.98, WHIP: 0.88 }),
    makePlayer(13, "Wyatt Langford", "TEX", "OF", "batter", 24, 38, { PA: 640, R: 89, HR: 26, RBI: 86, SB: 21, AVG: 0.274 }, "sleeper"),
    makePlayer(14, "William Contreras", "MIL", "C", "batter", 23, 35, { PA: 625, R: 88, HR: 24, RBI: 88, SB: 8, AVG: 0.281 }),
  ];

  const drafts: DraftSummary[] = [
    { id: 1, name: "Main Event Demo Snake", num_teams: 12, draft_type: "snake", draft_rounds: 23, draft_slot: 4, current_pick: 1, current_round: 1, total_picks: 276, status: "active", entry_fee: 0, notes: "Synthetic 12-team draft room", my_team_count: 0, total_drafted_count: 0, created_at: now, updated_at: now },
  ];

  return { settings, drafts, activeDraftId: 1, players };
}

function getBbState(): BaseballDemoState {
  return loadSlice("bullpen", buildInitialBaseballState);
}

function saveBbState(st: BaseballDemoState): void {
  saveSlice("bullpen", st);
}

function buildDraftBoard(st: BaseballDemoState): DraftBoardResponse {
  const d = st.drafts.find((x) => x.id === st.activeDraftId) ?? st.drafts[0];
  const myTeam = st.players.filter((p) => p.draft_status === "my_team");
  const others = st.players.filter((p) => p.draft_status === "drafted");
  const available = st.players.filter((p) => p.draft_status === "available");

  return {
    draft_id: d.id,
    draft_name: d.name,
    draft_status: d.status,
    league_name: st.settings.name,
    num_teams: d.num_teams,
    draft_type: d.draft_type,
    draft_rounds: d.draft_rounds,
    draft_slot: d.draft_slot,
    current_pick: d.current_pick,
    current_round: d.current_round,
    total_picks: d.total_picks,
    on_clock_slot: 4,
    is_my_turn: true,
    picks_until_my_turn: 0,
    next_my_picks: [{ round: d.current_round + 1, pick: d.current_pick + 16, picks_away: 16 }],
    budget: 260,
    spent: myTeam.reduce((s, p) => s + (p.drafted_price ?? p.dollars), 0),
    remaining_budget: Math.max(0, 260 - myTeam.reduce((s, p) => s + (p.drafted_price ?? p.dollars), 0)),
    total_roster_spots: 23,
    filled_spots: myTeam.length,
    open_spots: Math.max(0, 23 - myTeam.length),
    active_capacity: 17,
    active_filled: myTeam.length,
    bench_capacity: 6,
    bench_filled: 0,
    min_ip: 1000,
    active_ip: myTeam.filter((p) => p.player_type === "pitcher").reduce((s, p) => s + Number(p.stats.IP || 0), 0),
    total_roster_ip: myTeam.filter((p) => p.player_type === "pitcher").reduce((s, p) => s + Number(p.stats.IP || 0), 0),
    hitter_count: myTeam.filter((p) => p.player_type === "batter").length,
    pitcher_count: myTeam.filter((p) => p.player_type === "pitcher").length,
    max_bid: 200,
    my_team: myTeam,
    bench_players: [],
    drafted_others: others,
    targets: st.players.filter((p) => p.tag === "target"),
    slots: [
      { slot: "OF", capacity: 5, filled: myTeam.filter((p) => p.positions.includes("OF")).length, players: myTeam.filter((p) => p.positions.includes("OF")) },
      { slot: "SS", capacity: 1, filled: myTeam.filter((p) => p.positions.includes("SS")).length, players: myTeam.filter((p) => p.positions.includes("SS")) },
      { slot: "P", capacity: 9, filled: myTeam.filter((p) => p.player_type === "pitcher").length, players: myTeam.filter((p) => p.player_type === "pitcher") },
    ],
    category_standings: [
      { category: "HR", group: "Hitting", team_value: myTeam.reduce((s, p) => s + Number(p.stats.HR || 0), 0), target_value: 280, pct_of_target: 25, is_rate: false, lower_is_better: false },
      { category: "K", group: "Pitching", team_value: myTeam.reduce((s, p) => s + Number(p.stats.K || 0), 0), target_value: 1250, pct_of_target: 20, is_rate: false, lower_is_better: false },
    ],
    depth_checks: [{ label: "Starting Pitching", current: myTeam.filter((p) => p.primary_pos === "SP").length, target_min: 5, target_max: 7, status: "ok", note: "On pace" }],
    best_available: available.map((p) => ({ ...p, fall_from_adp: 0, likely_gone_before_next: p.adp != null && p.adp <= d.current_pick + 12 })),
    pick_log: [],
    my_picks_by_round: [],
  };
}

export function handleBaseballDemoRequest(req: DemoParsedRequest): unknown | undefined {
  const { path, method, query, body } = req;
  if (!path.startsWith("/api/baseball/")) return undefined;

  const st = getBbState();

  if (path === "/api/baseball/settings") {
    if (method === "PUT") {
      st.settings = { ...st.settings, ...(body as Partial<BaseballLeagueSettings>), updated_at: nowIso() };
      saveBbState(st);
    }
    return st.settings;
  }

  if (path === "/api/baseball/rater") {
    const typeFilter = query.get("player_type");
    const posFilter = query.get("position");
    const filtered = st.players.filter((p) => {
      if (typeFilter && typeFilter !== "all" && p.player_type !== typeFilter) return false;
      if (posFilter && posFilter !== "ALL" && !p.positions.includes(posFilter)) return false;
      return true;
    });
    return {
      draft_id: st.activeDraftId,
      draft_name: st.drafts[0].name,
      source: "Steamer/ZiPS Consensus",
      projection_season: 2026,
      available_sources: ["Steamer/ZiPS Consensus", "Steamer", "ZiPS"],
      available_teams: Array.from(new Set(st.players.map((p) => p.team))).sort(),
      hitting_categories: st.settings.hitting_categories,
      pitching_categories: st.settings.pitching_categories,
      total_count: filtered.length,
      drafted_count: st.players.filter((p) => p.draft_status !== "available").length,
      my_team_count: st.players.filter((p) => p.draft_status === "my_team").length,
      players: filtered,
    } as PlayerRaterResponse;
  }

  if (path === "/api/baseball/consensus") {
    return {
      projection_season: 2026,
      systems: [
        { system_name: "Steamer", season: 2026, batters: 10, pitchers: 4, weight: 0.5, updated_at: nowIso() },
        { system_name: "ZiPS", season: 2026, batters: 10, pitchers: 4, weight: 0.5, updated_at: nowIso() },
      ],
      consensus_weights: st.settings.consensus_weights,
      top_sleepers: st.players.filter((p) => p.tag === "sleeper"),
      top_busts: [],
      high_variance: [],
    } as ConsensusSummaryResponse;
  }

  if (path === "/api/baseball/radar") {
    const ptype = (query.get("player_type") || "batter") as "batter" | "pitcher";
    const list = st.players.filter((p) => p.player_type === ptype);
    const toCand = (p: PlayerRaterRow, sig: string): RadarCandidate => ({
      player_id: p.player_id, name: p.name, team: p.team, primary_pos: p.primary_pos, player_type: p.player_type, age: p.age, signal: sig, breakout_score: p.breakout_score ?? 75, dollars: p.dollars, adp: p.adp, statcast: p.statcast, actual_stats: p.stats, reasons: p.breakout_reasons || [],
    });
    return {
      season: 2026,
      prev_season: 2025,
      player_type: ptype,
      buy_low: list.slice(0, 3).map((p) => toCand(p, "Buy Low")),
      sell_high: list.slice(-2).map((p) => toCand(p, "Sell High")),
      scatter_points: list.map((p) => toCand(p, p.breakout_signal || "Neutral")),
    } as BreakoutRadarResponse;
  }

  if (path === "/api/baseball/scratchpad") {
    const tagged = st.players.filter((p) => p.tag || p.draft_status === "my_team");
    return {
      draft_id: st.activeDraftId,
      draft_name: st.drafts[0].name,
      source: "Consensus",
      total_tagged: tagged.length,
      counts_by_tag: { target: tagged.filter((p) => p.tag === "target").length, sleeper: tagged.filter((p) => p.tag === "sleeper").length, avoid: 0 },
      num_teams: 12,
      draft_slot: 4,
      current_pick: st.drafts[0].current_pick,
      players: tagged.map((p) => ({ ...p, estimated_round: Math.ceil((p.adp || 12) / 12), likely_gone_before_next: false })),
    } as ScratchPadResponse;
  }

  if (path === "/api/baseball/draft/board") {
    return buildDraftBoard(st);
  }
  if (path === "/api/baseball/drafts") {
    return st.drafts;
  }
  if (path === "/api/baseball/portfolio/exposure") {
    return {
      source: "Consensus",
      total_drafts: st.drafts.length,
      active_drafts: 1,
      completed_drafts: 0,
      unique_players_owned: st.players.filter((p) => p.draft_status === "my_team").length,
      total_picks_made: st.players.filter((p) => p.draft_status === "my_team").length,
      drafts: [],
      exposures: [],
    } as PortfolioExposureResponse;
  }
  if (path === "/api/baseball/depth-charts") {
    return { draft_id: 1, draft_name: st.drafts[0].name, source: "Demo", synced_teams_count: 2, total_il_players: 0, closer_committee_count: 0, teams: [], all_il_players: [] } as DepthChartsResponse;
  }
  if (path === "/api/baseball/news") {
    return { articles: [{ title: "Garrett Crochet Impresses in Early Bullpen Sessions", url: "https://example.com", publisher: "Demo Baseball Wire", category: "Pitching", published_at: nowIso(), summary: "Fastball velocity sitting 97+ mph.", topics: ["Velocity"], matched_players: [], mentions_tagged: true, mentions_my_team: false }], feeds: [], categories: ["Pitching", "Injury"], publishers: ["Demo Baseball Wire"], updated_at: nowIso(), has_gemini_key: true } as BaseballNewsResponse;
  }
  if (path === "/api/baseball/youtube") {
    return { channels: [], videos: [], updated_at: nowIso(), has_gemini_key: true } as BaseballYouTubeFeedResponse;
  }

  const pDraft = path.match(/^\/api\/baseball\/players\/(\d+)\/draft$/);
  if (pDraft && method === "POST") {
    const pid = Number(pDraft[1]);
    const p = body as { status?: string; roster_slot?: string; drafted_price?: number };
    const pl = st.players.find((x) => x.player_id === pid);
    if (pl) {
      pl.draft_status = p.status || "my_team";
      pl.roster_slot = p.roster_slot || pl.primary_pos;
      pl.drafted_price = p.drafted_price ?? pl.dollars;
      st.drafts[0].current_pick += 1;
      saveBbState(st);
    }
    return buildDraftBoard(st);
  }
  const pScout = path.match(/^\/api\/baseball\/players\/(\d+)\/ai-scout$/);
  if (pScout) {
    const pid = Number(pScout[1]);
    const pl = st.players.find((x) => x.player_id === pid) ?? st.players[0];
    return { player_id: pl.player_id, name: pl.name, headline: `${pl.name}: $${pl.dollars} 5×5 Consensus Valuation`, draft_verdict: "Target", fair_auction_range: `$${Math.max(1, pl.dollars - 3)}–$${pl.dollars + 4}`, summary: `${pl.name} anchors 5×5 value with strong category floor.`, strengths: ["Multi-category contributor"], risks: ["Standard injury variance"], statcast_takeaway: "Elite expected metrics support ADP.", draft_strategy: "Target near fair ADP.", model_used: "credenza-demo", cached: true, generated_at: nowIso() } as PlayerAiScoutResponse;
  }
  const pMatch = path.match(/^\/api\/baseball\/players\/(\d+)$/);
  if (pMatch) {
    const pid = Number(pMatch[1]);
    const pl = st.players.find((x) => x.player_id === pid) ?? st.players[0];
    if (method === "PATCH") {
      Object.assign(pl, body as Partial<PlayerRaterRow>);
      saveBbState(st);
      return pl;
    }
    return { player: pl, projections: [{ system_name: "Steamer/ZiPS", season: 2026, player_type: pl.player_type, stats: pl.stats }] } as PlayerDetailResponse;
  }

  return { ok: true };
}
