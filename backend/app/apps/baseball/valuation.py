import math
import sqlite3
import statistics
from typing import Any, Dict, List, Optional, Tuple

from .rosters import canonical_team_abbr, derive_roles_for_players, get_park_factor, is_il_status
from .schema import get_league_settings, list_drafts, resolve_draft


def _load_adp_delta_map(conn: sqlite3.Connection) -> Dict[int, Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT player_id, snapshot_date, adp
        FROM baseball_adp_history
        WHERE adp > 0 AND adp < 900
          AND snapshot_date >= date('now', '-30 days')
        ORDER BY snapshot_date ASC, id ASC
        """
    ).fetchall()
    by_pid: Dict[int, Dict[str, float]] = {}
    for r in rows:
        pid = int(r["player_id"])
        by_pid.setdefault(pid, {})[str(r["snapshot_date"])] = float(r["adp"])

    out: Dict[int, Dict[str, Any]] = {}
    for pid, date_map in by_pid.items():
        if len(date_map) < 2:
            continue
        dates = sorted(date_map.keys())
        first_adp = date_map[dates[0]]
        latest_adp = date_map[dates[-1]]
        out[pid] = {
            "adp_prev": round(first_adp, 1),
            "adp_delta": round(first_adp - latest_adp, 1),
        }
    return out


def _load_exposure_map(
    conn: sqlite3.Connection,
    include_archived: bool = False,
) -> Tuple[int, Dict[int, Dict[str, Any]]]:
    all_drafts = list_drafts(conn)
    included = all_drafts if include_archived else [d for d in all_drafts if d["status"] != "archived"]
    if not included and all_drafts:
        included = all_drafts
    total_drafts = len(included)
    if total_drafts == 0:
        return 0, {}

    draft_ids = [int(d["id"]) for d in included]
    placeholders = ",".join("?" for _ in draft_ids)
    rows = conn.execute(
        f"""
        SELECT pk.player_id, pk.draft_id, pk.drafted_round, pk.drafted_pick,
               d.name AS draft_name, d.draft_slot
        FROM baseball_draft_picks pk
        JOIN baseball_drafts d ON d.id = pk.draft_id
        WHERE pk.status = 'my_team' AND pk.draft_id IN ({placeholders})
        ORDER BY d.id ASC, COALESCE(pk.drafted_pick, 99999) ASC
        """,
        draft_ids,
    ).fetchall()

    out: Dict[int, Dict[str, Any]] = {}
    for r in rows:
        pid = int(r["player_id"])
        entry = {
            "draft_id": int(r["draft_id"]),
            "draft_name": str(r["draft_name"]),
            "draft_slot": int(r["draft_slot"] or 8),
            "drafted_round": int(r["drafted_round"]) if r["drafted_round"] is not None else None,
            "drafted_pick": int(r["drafted_pick"]) if r["drafted_pick"] is not None else None,
        }
        bucket = out.setdefault(
            pid,
            {"count": 0, "pct": 0.0, "draft_names": [], "entries": [], "picks": []},
        )
        bucket["count"] += 1
        bucket["draft_names"].append(entry["draft_name"])
        bucket["entries"].append(entry)
        if entry["drafted_pick"] is not None:
            bucket["picks"].append(entry["drafted_pick"])

    for bucket in out.values():
        bucket["pct"] = round((bucket["count"] / max(1, total_drafts)) * 100.0, 1)

    return total_drafts, out

RATE_CATS_HITTING = {"AVG", "OBP", "SLG", "OPS", "WOBA", "ISO"}
RATE_CATS_PITCHING = {"ERA", "WHIP", "K9", "K/9", "FIP", "K-BB%"}
LOWER_IS_BETTER = {"ERA", "WHIP", "FIP"}

HITTER_SLOT_KEYS = ("C", "1B", "2B", "3B", "SS", "MI", "CI", "OF", "UTIL")
PITCHER_SLOT_KEYS = ("SP", "RP", "P")


def _safe_stdev(values: List[float], floor: float = 0.01) -> float:
    if len(values) < 2:
        return floor
    sd = statistics.pstdev(values)
    return sd if sd > 1e-6 else floor


def _get_projection_season(conn: sqlite3.Connection, settings: Dict[str, Any]) -> int:
    row = conn.execute("SELECT MAX(season) AS s FROM baseball_projections").fetchone()
    if row and row["s"] is not None:
        return int(row["s"])
    return int(settings.get("active_season") or 2026) + 1


def _get_available_sources(conn: sqlite3.Connection) -> List[str]:
    systems = [
        r["system_name"]
        for r in conn.execute(
            "SELECT DISTINCT system_name FROM baseball_projections ORDER BY system_name ASC"
        ).fetchall()
    ]
    sources: List[str] = []
    if systems:
        sources.append("consensus")
        sources.extend(systems)
    has_actual = conn.execute("SELECT 1 FROM baseball_season_stats LIMIT 1").fetchone()
    if has_actual:
        sources.append("actual")
    return sources or ["consensus"]


def _build_statcast_payload(sc: Dict[str, Any]) -> Dict[str, Any]:
    sc_woba = sc.get("woba")
    if sc_woba is None and sc.get("obp") is not None and sc.get("slg") is not None:
        sc_woba = round(0.45 * float(sc["obp"]) + 0.26 * float(sc["slg"]), 3)
    xwoba_val = sc.get("xwoba")
    xba_val = sc.get("xba")
    xslg_val = sc.get("xslg")
    xera_val = sc.get("xera")
    actual_avg = sc.get("avg")
    actual_slg = sc.get("slg")
    actual_era = sc.get("era")
    return {
        "xba": xba_val,
        "xslg": xslg_val,
        "xwoba": xwoba_val,
        "xera": xera_val,
        "barrel_pct": sc.get("barrel_pct"),
        "hard_hit_pct": sc.get("hard_hit_pct"),
        "avg_ev": sc.get("avg_ev"),
        "max_ev": sc.get("max_ev"),
        "sweet_spot_pct": sc.get("sweet_spot_pct"),
        "bat_speed": sc.get("bat_speed"),
        "fast_swing_pct": sc.get("fast_swing_pct"),
        "squared_up_pct": sc.get("squared_up_pct"),
        "blast_pct": sc.get("blast_pct"),
        "whiff_pct": sc.get("whiff_pct"),
        "chase_pct": sc.get("chase_pct"),
        "z_contact_pct": sc.get("z_contact_pct"),
        "pull_pct": sc.get("pull_pct"),
        "csw_pct": sc.get("csw_pct"),
        "stuff_plus": sc.get("stuff_plus"),
        "sprint_speed": sc.get("sprint_speed"),
        "fb_velo": sc.get("fb_velo"),
        "gb_pct": sc.get("gb_pct"),
        "f_strike_pct": sc.get("f_strike_pct"),
        "h2_pa": sc.get("h2_pa"),
        "h2_ops": sc.get("h2_ops"),
        "h2_hr": sc.get("h2_hr"),
        "h2_sb": sc.get("h2_sb"),
        "h2_k_pct": sc.get("h2_k_pct"),
        "h2_ip": sc.get("h2_ip"),
        "h2_era": sc.get("h2_era"),
        "h2_k_bb_pct": sc.get("h2_k_bb_pct"),
        "woba": sc_woba,
        "fip": sc.get("fip"),
        "xfip": sc.get("xfip"),
        "siera": sc.get("siera"),
        "k_bb_pct": sc.get("k_bb_pct"),
        "babip": sc.get("babip"),
        "iso": sc.get("iso"),
        "wrc_plus": sc.get("wrc_plus"),
        "actual_avg": actual_avg,
        "actual_slg": actual_slg,
        "actual_era": actual_era,
        "actual_whip": sc.get("whip"),
        "xwoba_diff": round(float(xwoba_val) - float(sc_woba), 3)
        if (xwoba_val is not None and sc_woba is not None)
        else None,
        "xba_diff": round(float(xba_val) - float(actual_avg), 3)
        if (xba_val is not None and actual_avg is not None)
        else None,
        "xslg_diff": round(float(xslg_val) - float(actual_slg), 3)
        if (xslg_val is not None and actual_slg is not None)
        else None,
        "xera_diff": round(float(actual_era) - float(xera_val), 2)
        if (actual_era is not None and xera_val is not None)
        else None,
    }


def _load_statcast_map(conn: sqlite3.Connection, active_season: int) -> Dict[int, Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT * FROM baseball_season_stats
        WHERE season = ?
        """,
        (active_season,),
    ).fetchall()
    if not rows:
        rows = conn.execute(
            """
            SELECT s.*
            FROM baseball_season_stats s
            JOIN (
                SELECT player_id, MAX(season) AS max_s
                FROM baseball_season_stats
                GROUP BY player_id
            ) latest ON latest.player_id = s.player_id AND latest.max_s = s.season
            """
        ).fetchall()
    return {int(r["player_id"]): dict(r) for r in rows}


def _weighted_avg(entries: List[Tuple[float, Optional[float]]]) -> Optional[float]:
    num = 0.0
    den = 0.0
    for w, val in entries:
        if val is not None and w > 0:
            num += w * float(val)
            den += w
    return (num / den) if den > 0 else None


def _build_consensus_rows(
    proj_rows: List[sqlite3.Row],
    weights: Dict[str, float],
) -> Dict[int, Dict[str, Any]]:
    grouped: Dict[int, List[sqlite3.Row]] = {}
    for r in proj_rows:
        grouped.setdefault(int(r["player_id"]), []).append(r)

    out: Dict[int, Dict[str, Any]] = {}
    for pid, list_r in grouped.items():
        # Filter to systems with positive weight if any match; otherwise equal-weight all present
        active_entries: List[Tuple[float, sqlite3.Row]] = []
        for r in list_r:
            w = float(weights.get(r["system_name"], 0.0))
            if w > 0:
                active_entries.append((w, r))
        if not active_entries:
            active_entries = [(1.0, r) for r in list_r]

        ptype = active_entries[0][1]["player_type"]
        rec: Dict[str, Any] = {"player_id": pid, "player_type": ptype, "systems_count": len(list_r)}
        if ptype == "batter":
            for fld in ("g", "pa", "ab", "r", "h", "hr", "rbi", "sb", "avg", "obp", "slg", "ops", "woba", "wrc_plus", "war", "adp"):
                val = _weighted_avg([(w, r[fld]) for w, r in active_entries])
                if val is not None:
                    rec[fld] = round(val, 3 if fld in ("avg", "obp", "slg", "ops", "woba") else 1)
                else:
                    rec[fld] = 0.0 if fld in ("g", "pa", "ab", "r", "h", "hr", "rbi", "sb") else None
        else:
            for fld in ("gs", "ip", "w", "qs", "sv", "hld", "er", "hits_allowed", "bb_allowed", "k", "era", "whip", "k9", "fip", "xfip", "war", "k_bb_pct", "adp"):
                val = _weighted_avg([(w, r[fld]) for w, r in active_entries])
                if val is not None:
                    rec[fld] = round(val, 2 if fld in ("era", "whip", "k9", "fip", "xfip", "ip") else 1)
                else:
                    rec[fld] = 0.0 if fld in ("gs", "ip", "w", "qs", "sv", "hld", "er", "hits_allowed", "bb_allowed", "k") else None
        out[pid] = rec
    return out


def _compute_category_raw(row: Dict[str, Any], cat: str) -> float:
    c = cat.upper()
    if c == "SV+HLD":
        return float(row.get("sv") or 0) + float(row.get("hld") or 0)
    if c == "K" or c == "SO":
        return float(row.get("k") if row.get("player_type") == "pitcher" else row.get("so") or 0)
    if c in ("K9", "K/9"):
        val = row.get("k9")
        if val is not None:
            return float(val)
        ip = float(row.get("ip") or 0)
        return (float(row.get("k") or 0) * 9.0 / ip) if ip > 0 else 0.0
    if c == "K-BB%":
        return float(row.get("k_bb_pct") or 0.0)
    key = c.lower()
    return float(row.get(key) or 0.0)


def _starter_demands_map(num_teams: int, roster_slots: Dict[str, int]) -> Dict[str, int]:
    c_dem = int(roster_slots.get("C", 0)) * num_teams
    b1_dem = int(roster_slots.get("1B", 0)) * num_teams
    b2_dem = int(roster_slots.get("2B", 0)) * num_teams
    ss_dem = int(roster_slots.get("SS", 0)) * num_teams
    b3_dem = int(roster_slots.get("3B", 0)) * num_teams
    mi_dem = int(roster_slots.get("MI", 0)) * num_teams
    ci_dem = int(roster_slots.get("CI", 0)) * num_teams
    of_dem = int(roster_slots.get("OF", 0)) * num_teams
    util_dem = int(roster_slots.get("UTIL", 0)) * num_teams
    sp_dem = int(roster_slots.get("SP", 0)) * num_teams
    rp_dem = int(roster_slots.get("RP", 0)) * num_teams
    p_dem = int(roster_slots.get("P", 0)) * num_teams

    return {
        "C": max(1, c_dem),
        "1B": max(1, b1_dem + ci_dem // 2 + util_dem // 6),
        "2B": max(1, b2_dem + mi_dem // 2 + util_dem // 6),
        "SS": max(1, ss_dem + mi_dem - (mi_dem // 2) + util_dem // 6),
        "3B": max(1, b3_dem + ci_dem - (ci_dem // 2) + util_dem // 6),
        "OF": max(1, of_dem + max(1, util_dem // 3)),
        "DH": max(1, util_dem // 2),
        "UTIL": max(1, util_dem),
        "SP": max(1, sp_dem + (p_dem * 2) // 3),
        "RP": max(1, rp_dem + p_dem - ((p_dem * 2) // 3)),
    }


def _positional_replacement_map(
    scored_rows: List[Dict[str, Any]],
    num_teams: int,
    roster_slots: Dict[str, int],
) -> Dict[str, float]:
    pos_demands = _starter_demands_map(num_teams, roster_slots)

    rep_z: Dict[str, float] = {}
    for pos, demand in pos_demands.items():
        elig = [
            r["total_z"]
            for r in scored_rows
            if pos in [p.strip().upper() for p in (r["positions"] or r["primary_pos"]).split("/")]
            or (pos == "UTIL" and r["player_type"] == "batter")
        ]
        if not elig:
            elig = [r["total_z"] for r in scored_rows if r["player_type"] == ("pitcher" if pos in ("SP", "RP") else "batter")]
        elig.sort(reverse=True)
        if not elig:
            rep_z[pos] = 0.0
        else:
            idx = min(len(elig) - 1, max(0, demand - 1))
            rep_z[pos] = elig[idx]
    return rep_z


def _compute_positional_scarcity(
    players: List[Dict[str, Any]],
    num_teams: int,
    draft_rounds: int,
    roster_slots: Dict[str, int],
    rep_map: Dict[str, float],
    survival_pick: int,
) -> List[Dict[str, Any]]:
    pos_demands = _starter_demands_map(num_teams, roster_slots)
    dc_scale = max(0.45, float(draft_rounds) / 50.0)
    reserve_mults = {
        "C": 3.0,
        "1B": 2.3,
        "2B": 2.3,
        "3B": 2.3,
        "SS": 2.3,
        "OF": 7.5,
        "SP": 9.3,
        "RP": 3.3,
    }

    rows: List[Dict[str, Any]] = []
    for pos in ("C", "1B", "2B", "3B", "SS", "OF", "SP", "RP"):
        elig = [
            p
            for p in players
            if pos in [t.strip().upper() for t in (p.get("positions") or p.get("primary_pos") or "").split("/") if t.strip()]
        ]
        elig_sorted = sorted(elig, key=lambda p: float(p.get("total_z") or 0.0), reverse=True)
        starter_demand = int(pos_demands.get(pos, num_teams))
        dc_reserve_demand = max(starter_demand, int(round(reserve_mults[pos] * num_teams * dc_scale)))

        rep_z = round(float(rep_map.get(pos, 0.0)), 2)
        top_z = round(float(elig_sorted[0].get("total_z") or 0.0), 2) if elig_sorted else 0.0
        if elig_sorted:
            res_idx = min(len(elig_sorted) - 1, max(0, dc_reserve_demand - 1))
            dc_reserve_z = round(float(elig_sorted[res_idx].get("total_z") or 0.0), 2)
        else:
            dc_reserve_z = 0.0

        elite_pool = [p for p in elig_sorted if float(p.get("total_z") or 0.0) >= 3.0]
        elite_total = len(elite_pool)
        elite_left = sum(1 for p in elite_pool if p.get("draft_status") == "available")

        startable_pool = [p for p in elig_sorted if float(p.get("total_z") or 0.0) >= rep_z]
        startable_total = len(startable_pool)
        startable_left = sum(1 for p in startable_pool if p.get("draft_status") == "available")
        pct_drafted = (
            round(((startable_total - startable_left) / startable_total) * 100.0, 1)
            if startable_total > 0
            else 0.0
        )

        avail_sorted = [p for p in elig_sorted if p.get("draft_status") == "available"]
        best_avail = avail_sorted[0] if avail_sorted else None
        best_avail_z = round(float(best_avail.get("total_z") or 0.0), 2) if best_avail else None

        surviving = [
            p
            for p in avail_sorted
            if p.get("adp") is None or float(p.get("adp") or 0.0) <= 0 or float(p.get("adp")) >= float(survival_pick)
        ]
        if surviving:
            next_turn_z = round(float(surviving[0].get("total_z") or 0.0), 2)
        elif avail_sorted:
            next_turn_z = rep_z
        else:
            next_turn_z = None

        drop_to_next = (
            round(max(0.0, float(best_avail_z) - float(next_turn_z)), 2)
            if (best_avail_z is not None and next_turn_z is not None)
            else 0.0
        )

        if drop_to_next >= 2.2 or (startable_total > 0 and startable_left <= max(2, int(startable_total * 0.2))):
            scarcity_tier = "critical"
        elif drop_to_next >= 1.2 or pct_drafted >= 65.0:
            scarcity_tier = "high"
        else:
            scarcity_tier = "normal"

        rows.append(
            {
                "position": pos,
                "starter_demand": starter_demand,
                "dc_reserve_demand": dc_reserve_demand,
                "rep_z": rep_z,
                "dc_reserve_z": dc_reserve_z,
                "top_z": top_z,
                "elite_total": elite_total,
                "elite_left": elite_left,
                "startable_total": startable_total,
                "startable_left": startable_left,
                "pct_drafted": pct_drafted,
                "best_available_name": best_avail["name"] if best_avail else "",
                "best_available_id": best_avail["player_id"] if best_avail else None,
                "best_available_z": best_avail_z,
                "best_available_adp": best_avail.get("adp") if best_avail else None,
                "next_turn_z": next_turn_z,
                "drop_to_next_turn_z": drop_to_next,
                "scarcity_tier": scarcity_tier,
            }
        )
    return rows


def _expected_adp_dollars(adp: float, num_teams: int, budget: int) -> float:
    # Smooth exponential decay across ~300 drafted picks calibrating #1 pick ~ $45-$52 in $260 leagues
    scale = budget / 260.0
    if adp <= 1:
        return round(46.0 * scale, 1)
    total_picks = max(120.0, num_teams * 23.0)
    raw = 46.0 * math.exp(-0.0155 * (adp - 1.0)) * scale
    if adp > total_picks:
        return round(max(0.0, raw - (adp - total_picks) * 0.05), 1)
    return round(raw, 1)


def compute_roto_valuations(
    conn: sqlite3.Connection,
    source: str = "consensus",
    projection_season: Optional[int] = None,
    draft_id: Optional[int] = None,
) -> Dict[str, Any]:
    settings = get_league_settings(conn)
    draft = resolve_draft(conn, draft_id)
    num_teams = int(draft.get("num_teams") or settings["num_teams"])
    budget = int(settings["budget"])
    hitter_pct = float(settings["hitter_budget_pct"]) / 100.0
    roster_slots = settings["roster_slots"]
    hitting_cats = [c.upper() for c in settings["hitting_categories"]]
    pitching_cats = [c.upper() for c in settings["pitching_categories"]]
    weights = settings["consensus_weights"]
    active_season = int(settings["active_season"])
    target_proj_season = projection_season or _get_projection_season(conn, settings)

    available_sources = _get_available_sources(conn)
    chosen_source = source if source in available_sources else available_sources[0]

    players_map = {
        int(r["id"]): dict(r)
        for r in conn.execute("SELECT * FROM baseball_players").fetchall()
    }
    tags_map = {
        int(r["player_id"]): dict(r)
        for r in conn.execute("SELECT * FROM baseball_draft_state").fetchall()
    }
    picks_map = {
        int(r["player_id"]): dict(r)
        for r in conn.execute(
            "SELECT * FROM baseball_draft_picks WHERE draft_id = ?",
            (draft["id"],),
        ).fetchall()
    }
    exp_total, exp_map = _load_exposure_map(conn, include_archived=False)
    adp_delta_map = _load_adp_delta_map(conn)
    statcast_map = _load_statcast_map(conn, active_season)
    _, _, breakout_map = _compute_breakout_signals_map(conn, active_season)

    stat_rows_by_pid: Dict[int, Dict[str, Any]] = {}
    if chosen_source == "actual":
        for pid, s in statcast_map.items():
            stat_rows_by_pid[pid] = s
    elif chosen_source == "consensus":
        proj_rows = conn.execute(
            "SELECT * FROM baseball_projections WHERE season = ?",
            (target_proj_season,),
        ).fetchall()
        if not proj_rows:
            proj_rows = conn.execute("SELECT * FROM baseball_projections").fetchall()
        stat_rows_by_pid = _build_consensus_rows(proj_rows, weights)
    else:
        proj_rows = conn.execute(
            "SELECT * FROM baseball_projections WHERE system_name = ? AND season = ?",
            (chosen_source, target_proj_season),
        ).fetchall()
        if not proj_rows:
            proj_rows = conn.execute(
                "SELECT * FROM baseball_projections WHERE system_name = ?",
                (chosen_source,),
            ).fetchall()
        for r in proj_rows:
            stat_rows_by_pid[int(r["player_id"])] = dict(r)

    bat_records: List[Dict[str, Any]] = []
    pit_records: List[Dict[str, Any]] = []

    for pid, st in stat_rows_by_pid.items():
        p = players_map.get(pid)
        if not p:
            continue
        merged = {**st}
        merged["player_id"] = pid
        merged["mlbam_id"] = p["mlbam_id"]
        merged["fangraphs_id"] = p["fangraphs_id"]
        merged["name"] = p["name"]
        merged["team"] = p["team"]
        merged["positions"] = p["positions"] or p["primary_pos"]
        merged["primary_pos"] = p["primary_pos"] or (p["positions"].split("/")[0] if p["positions"] else "")
        merged["player_type"] = p["player_type"]
        merged["age"] = p["age"]
        raw_adp = p.get("adp") if p.get("adp") is not None else st.get("adp")
        merged["adp"] = float(raw_adp) if (raw_adp is not None and 0 < float(raw_adp) < 900) else None
        raw_min = p.get("adp_min")
        raw_max = p.get("adp_max")
        merged["adp_min"] = float(raw_min) if (raw_min is not None and 0 < float(raw_min) < 900) else None
        merged["adp_max"] = float(raw_max) if (raw_max is not None and 0 < float(raw_max) < 900) else None
        merged["roster_status"] = p.get("roster_status") or ""
        merged["roster_status_desc"] = p.get("roster_status_desc") or ""
        merged["on_40_man"] = bool(p["on_40_man"]) if p.get("on_40_man") is not None else None
        merged["depth_pos"] = p.get("depth_pos") or ""
        merged["depth_order"] = p.get("depth_order")
        merged["lineup_slot"] = p.get("lineup_slot")
        merged["role_tag"] = p.get("role_tag") or ""
        merged["platoon_note"] = p.get("platoon_note") or ""
        merged["roster_source"] = p.get("roster_source") or ""
        if p["player_type"] == "batter":
            if float(merged.get("pa") or 0) < 20 and float(merged.get("ab") or 0) < 20:
                continue
            bat_records.append(merged)
        else:
            if float(merged.get("ip") or 0) < 8:
                continue
            pit_records.append(merged)

    # Sort rough pre-rank to pick representative draftable reference pool for Z-score baselines
    hitter_spots = max(12, num_teams * sum(int(roster_slots.get(k, 0)) for k in HITTER_SLOT_KEYS))
    pitcher_spots = max(12, num_teams * sum(int(roster_slots.get(k, 0)) for k in PITCHER_SLOT_KEYS))

    bat_pool_sorted = sorted(
        bat_records,
        key=lambda r: float(r.get("hr") or 0) * 3 + float(r.get("r") or 0) + float(r.get("rbi") or 0) + float(r.get("sb") or 0) * 2.5 + float(r.get("pa") or 0) * 0.15,
        reverse=True,
    )
    pit_pool_sorted = sorted(
        pit_records,
        key=lambda r: float(r.get("k") or 0) * 0.8 + float(r.get("w") or 0) * 6 + float(r.get("qs") or 0) * 5 + float(r.get("sv") or 0) * 5 + float(r.get("ip") or 0) * 0.3,
        reverse=True,
    )

    bat_ref = bat_pool_sorted[: min(len(bat_pool_sorted), max(hitter_spots, 20))]
    pit_ref = pit_pool_sorted[: min(len(pit_pool_sorted), max(pitcher_spots, 20))]

    # Compute Batter Z-scores (volume-weighted rate impacts)
    if bat_ref:
        tot_ab = sum(max(1.0, float(r.get("ab") or r.get("pa") or 1)) for r in bat_ref)
        tot_pa = sum(max(1.0, float(r.get("pa") or r.get("ab") or 1)) for r in bat_ref)
        mean_ab = tot_ab / len(bat_ref)
        mean_pa = tot_pa / len(bat_ref)
        pool_avg = sum((float(r.get("avg") or 0.245)) * max(1.0, float(r.get("ab") or 1)) for r in bat_ref) / max(tot_ab, 1.0)
        pool_obp = sum((float(r.get("obp") or 0.315)) * max(1.0, float(r.get("pa") or 1)) for r in bat_ref) / max(tot_pa, 1.0)
        pool_slg = sum((float(r.get("slg") or 0.400)) * max(1.0, float(r.get("ab") or 1)) for r in bat_ref) / max(tot_ab, 1.0)
        pool_ops = sum((float(r.get("ops") or 0.715)) * max(1.0, float(r.get("pa") or 1)) for r in bat_ref) / max(tot_pa, 1.0)

        def _bat_val_for_cat(r: Dict[str, Any], cat: str) -> float:
            ab = max(1.0, float(r.get("ab") or r.get("pa") or 1.0))
            pa = max(1.0, float(r.get("pa") or r.get("ab") or 1.0))
            if cat == "AVG":
                return ((float(r.get("avg") or pool_avg) - pool_avg) * ab) / max(mean_ab, 1.0)
            if cat == "OBP":
                return ((float(r.get("obp") or pool_obp) - pool_obp) * pa) / max(mean_pa, 1.0)
            if cat == "SLG":
                return ((float(r.get("slg") or pool_slg) - pool_slg) * ab) / max(mean_ab, 1.0)
            if cat == "OPS":
                return ((float(r.get("ops") or pool_ops) - pool_ops) * pa) / max(mean_pa, 1.0)
            return _compute_category_raw(r, cat)

        bat_cat_stats: Dict[str, Tuple[float, float]] = {}
        for cat in hitting_cats:
            vals = [_bat_val_for_cat(r, cat) for r in bat_ref]
            bat_cat_stats[cat] = (statistics.mean(vals), _safe_stdev(vals))

        for r in bat_records:
            z_map: Dict[str, float] = {}
            for cat in hitting_cats:
                mu, sd = bat_cat_stats[cat]
                z = (_bat_val_for_cat(r, cat) - mu) / sd
                z_map[cat] = round(max(-4.5, min(6.0, z)), 2)
            r["z_by_cat"] = z_map
            r["total_z"] = round(sum(z_map.values()), 2)

    # Compute Pitcher Z-scores
    if pit_ref:
        tot_ip = sum(max(1.0, float(r.get("ip") or 1.0)) for r in pit_ref)
        mean_ip = tot_ip / len(pit_ref)
        pool_era = sum((float(r.get("era") or 4.00)) * max(1.0, float(r.get("ip") or 1.0)) for r in pit_ref) / max(tot_ip, 1.0)
        pool_whip = sum((float(r.get("whip") or 1.24)) * max(1.0, float(r.get("ip") or 1.0)) for r in pit_ref) / max(tot_ip, 1.0)
        pool_fip = sum((float(r.get("fip") or pool_era)) * max(1.0, float(r.get("ip") or 1.0)) for r in pit_ref) / max(tot_ip, 1.0)

        def _pit_val_for_cat(r: Dict[str, Any], cat: str) -> float:
            ip = max(1.0, float(r.get("ip") or 1.0))
            if cat == "ERA":
                return ((pool_era - float(r.get("era") if r.get("era") is not None else pool_era)) * ip) / max(mean_ip, 1.0)
            if cat == "WHIP":
                return ((pool_whip - float(r.get("whip") if r.get("whip") is not None else pool_whip)) * ip) / max(mean_ip, 1.0)
            if cat == "FIP":
                return ((pool_fip - float(r.get("fip") if r.get("fip") is not None else pool_fip)) * ip) / max(mean_ip, 1.0)
            return _compute_category_raw(r, cat)

        pit_cat_stats: Dict[str, Tuple[float, float]] = {}
        for cat in pitching_cats:
            vals = [_pit_val_for_cat(r, cat) for r in pit_ref]
            pit_cat_stats[cat] = (statistics.mean(vals), _safe_stdev(vals))

        for r in pit_records:
            z_map = {}
            for cat in pitching_cats:
                mu, sd = pit_cat_stats[cat]
                z = (_pit_val_for_cat(r, cat) - mu) / sd
                z_map[cat] = round(max(-4.5, min(6.0, z)), 2)
            r["z_by_cat"] = z_map
            r["total_z"] = round(sum(z_map.values()), 2)

    all_records = bat_records + pit_records
    rep_map = _positional_replacement_map(all_records, num_teams, roster_slots)

    for r in all_records:
        elig_pos = [p.strip().upper() for p in (r["positions"] or r["primary_pos"]).split("/") if p.strip()]
        if not elig_pos:
            elig_pos = ["SP" if r["player_type"] == "pitcher" else "UTIL"]
        # Use best (lowest) replacement threshold across eligible positions (positional scarcity premium!)
        rep_candidates = [rep_map.get(p, 0.0) for p in elig_pos if p in rep_map]
        rep_z = min(rep_candidates) if rep_candidates else rep_map.get("UTIL" if r["player_type"] == "batter" else "SP", 0.0)
        r["var_z"] = round(r["total_z"] - rep_z, 2)

    # Convert VAR Z-scores to Roto Auction Dollars separately for hitters and pitchers
    total_league_cash = float(num_teams * budget)
    hitter_cash_pool = max(10.0, total_league_cash * hitter_pct - min(len(bat_records), hitter_spots) * 1.0)
    pitcher_cash_pool = max(10.0, total_league_cash * (1.0 - hitter_pct) - min(len(pit_records), pitcher_spots) * 1.0)

    pos_bat_var = sum(max(0.0, r["var_z"]) for r in bat_records)
    pos_pit_var = sum(max(0.0, r["var_z"]) for r in pit_records)
    bat_dollar_per_z = hitter_cash_pool / max(pos_bat_var, 1.0)
    pit_dollar_per_z = pitcher_cash_pool / max(pos_pit_var, 1.0)

    for r in all_records:
        dpz = bat_dollar_per_z if r["player_type"] == "batter" else pit_dollar_per_z
        raw_dollars = 1.0 + r["var_z"] * dpz
        r["dollars"] = round(max(-15.0, raw_dollars), 1)
        cats = hitting_cats if r["player_type"] == "batter" else pitching_cats
        m_map: Dict[str, float] = {}
        per_cat_rep = (r["total_z"] - r["var_z"]) / max(len(cats), 1)
        for cat in cats:
            z_val = r["z_by_cat"].get(cat, 0.0)
            m_map[cat] = round((z_val - per_cat_rep) * dpz + (1.0 / max(len(cats), 1)), 1)
        r["m_by_cat"] = m_map

    # Sort descending by Dollars for overall & position ranks
    all_records.sort(key=lambda r: (r["dollars"], r["total_z"]), reverse=True)
    pos_counters: Dict[str, int] = {}
    for idx, r in enumerate(all_records, start=1):
        r["overall_rank"] = idx
        ppos = r["primary_pos"] or ("SP" if r["player_type"] == "pitcher" else "UTIL")
        pos_counters[ppos] = pos_counters.get(ppos, 0) + 1
        r["pos_rank"] = pos_counters[ppos]

    # Build final response rows
    teams_set = set()
    drafted_count = 0
    my_team_count = 0
    output_players: List[Dict[str, Any]] = []

    for r in all_records:
        pid = r["player_id"]
        if r["team"]:
            teams_set.add(r["team"])
        pk_state = picks_map.get(pid, {})
        t_state = tags_map.get(pid, {})
        d_status = pk_state.get("status") or "available"
        if d_status != "available":
            drafted_count += 1
        if d_status == "my_team":
            my_team_count += 1
        exp = exp_map.get(pid)

        adp = r.get("adp")
        adp_surplus = None
        rank_vs_adp = None
        if adp is not None and float(adp) > 0:
            exp_dollars = _expected_adp_dollars(float(adp), num_teams, budget)
            adp_surplus = round(r["dollars"] - exp_dollars, 1)
            rank_vs_adp = round(float(adp) - float(r["overall_rank"]), 1)

        sc = statcast_map.get(pid, {})
        statcast_payload = _build_statcast_payload(sc)
        bk = breakout_map.get((pid, r["player_type"]))
        bk_archetypes = (
            _finalize_breakout_archetypes(
                bk["base_archetypes"],
                bk["breakout_score"],
                r.get("age"),
                adp,
                r["dollars"],
            )
            if bk
            else []
        )

        if r["player_type"] == "batter":
            stats_payload = {
                "g": r.get("g"),
                "pa": r.get("pa"),
                "ab": r.get("ab"),
                "r": r.get("r"),
                "h": r.get("h"),
                "hr": r.get("hr"),
                "rbi": r.get("rbi"),
                "sb": r.get("sb"),
                "avg": r.get("avg"),
                "obp": r.get("obp"),
                "slg": r.get("slg"),
                "ops": r.get("ops"),
                "woba": r.get("woba"),
                "wrc_plus": r.get("wrc_plus"),
                "war": r.get("war"),
            }
        else:
            sv_v = float(r.get("sv") or 0)
            hld_v = float(r.get("hld") or 0)
            stats_payload = {
                "gs": r.get("gs"),
                "ip": r.get("ip"),
                "w": r.get("w"),
                "qs": r.get("qs"),
                "sv": sv_v,
                "hld": hld_v,
                "sv_hld": round(sv_v + hld_v, 1),
                "er": r.get("er"),
                "hits_allowed": r.get("hits_allowed"),
                "bb_allowed": r.get("bb_allowed"),
                "k": r.get("k"),
                "era": r.get("era"),
                "whip": r.get("whip"),
                "k9": r.get("k9"),
                "fip": r.get("fip"),
                "xfip": r.get("xfip"),
                "k_bb_pct": r.get("k_bb_pct"),
                "war": r.get("war"),
            }

        output_players.append(
            {
                "player_id": pid,
                "mlbam_id": r["mlbam_id"],
                "fangraphs_id": r["fangraphs_id"],
                "name": r["name"],
                "team": r["team"],
                "positions": r["positions"],
                "primary_pos": r["primary_pos"],
                "player_type": r["player_type"],
                "age": r["age"],
                "adp": adp,
                "adp_min": r.get("adp_min"),
                "adp_max": r.get("adp_max"),
                "adp_delta": (adp_delta_map.get(pid) or {}).get("adp_delta"),
                "park_factor": get_park_factor(r["team"]),
                "overall_rank": r["overall_rank"],
                "pos_rank": r["pos_rank"],
                "dollars": r["dollars"],
                "total_z": r["total_z"],
                "var_z": r["var_z"],
                "adp_surplus": adp_surplus,
                "rank_vs_adp": rank_vs_adp,
                "stats": stats_payload,
                "z_by_cat": r["z_by_cat"],
                "m_by_cat": r["m_by_cat"],
                "statcast": statcast_payload,
                "draft_status": d_status,
                "drafted_price": pk_state.get("drafted_price"),
                "drafted_round": pk_state.get("drafted_round"),
                "drafted_pick": pk_state.get("drafted_pick"),
                "queue_order": t_state.get("queue_order"),
                "roster_slot": pk_state.get("roster_slot") or "",
                "tag": t_state.get("tag") or "",
                "notes": t_state.get("notes") or "",
                "exposure_count": exp["count"] if exp else 0,
                "exposure_total_drafts": exp_total,
                "exposure_pct": exp["pct"] if exp else 0.0,
                "owned_draft_names": list(exp["draft_names"]) if exp else [],
                "breakout_score": bk["breakout_score"] if bk else None,
                "breakout_signal": bk["signal"] if bk else "",
                "breakout_archetypes": bk_archetypes,
                "breakout_reasons": list(bk["reasons"]) if bk else [],
                "roster_status": r.get("roster_status") or "",
                "roster_status_desc": r.get("roster_status_desc") or "",
                "on_40_man": r.get("on_40_man"),
                "depth_pos": r.get("depth_pos") or "",
                "depth_order": r.get("depth_order"),
                "lineup_slot": r.get("lineup_slot"),
                "role_tag": r.get("role_tag") or "",
                "derived_role": "",
                "platoon_note": r.get("platoon_note") or "",
                "roster_source": r.get("roster_source") or "",
            }
        )

    roles_map = derive_roles_for_players(output_players)
    for row_out in output_players:
        row_out["derived_role"] = roles_map.get(int(row_out["player_id"]), "")

    d_rounds = int(draft.get("draft_rounds") or 50)
    d_slot = max(1, min(num_teams, int(draft.get("draft_slot") or 8)))
    t_picks = num_teams * d_rounds
    c_pick = max(1, min(t_picks, int(draft.get("current_pick") or 1)))
    c_rnd, on_clk = slot_for_overall_pick(c_pick, num_teams)
    next_pks: List[int] = []
    for rnd in range(c_rnd, d_rounds + 1):
        pk = snake_pick_for_slot(rnd, d_slot, num_teams)
        if pk >= c_pick:
            next_pks.append(pk)
            if len(next_pks) >= 2:
                break
    surv_pick = next_pks[1] if (on_clk == d_slot and len(next_pks) > 1) else (next_pks[0] if next_pks else t_picks)
    positional_scarcity = _compute_positional_scarcity(
        output_players, num_teams, d_rounds, roster_slots, rep_map, surv_pick
    )

    return {
        "draft_id": draft["id"],
        "draft_name": draft["name"],
        "source": chosen_source,
        "projection_season": target_proj_season,
        "available_sources": available_sources,
        "available_teams": sorted(teams_set),
        "hitting_categories": settings["hitting_categories"],
        "pitching_categories": settings["pitching_categories"],
        "total_count": len(output_players),
        "drafted_count": drafted_count,
        "my_team_count": my_team_count,
        "players": output_players,
        "positional_scarcity": positional_scarcity,
    }


def compute_consensus_summary(conn: sqlite3.Connection) -> Dict[str, Any]:
    settings = get_league_settings(conn)
    target_season = _get_projection_season(conn, settings)
    weights = settings["consensus_weights"]

    sys_rows = conn.execute(
        """
        SELECT system_name, season, player_type, COUNT(*) AS player_count, MAX(updated_at) AS updated_at
        FROM baseball_projections
        GROUP BY system_name, season, player_type
        ORDER BY season DESC, system_name ASC
        """
    ).fetchall()

    systems_info: Dict[str, Dict[str, Any]] = {}
    for r in sys_rows:
        sname = r["system_name"]
        entry = systems_info.setdefault(
            sname,
            {
                "system_name": sname,
                "season": int(r["season"]),
                "batters": 0,
                "pitchers": 0,
                "weight": float(weights.get(sname, 1.0)),
                "updated_at": r["updated_at"],
            },
        )
        if r["player_type"] == "batter":
            entry["batters"] += int(r["player_count"])
        else:
            entry["pitchers"] += int(r["player_count"])

    consensus = compute_roto_valuations(conn, source="consensus", projection_season=target_season)
    players = consensus["players"]

    # ADP sleepers & busts
    with_adp = [p for p in players if p.get("adp_surplus") is not None]
    sleepers = sorted(with_adp, key=lambda p: p["adp_surplus"], reverse=True)[:15]
    busts = sorted(with_adp, key=lambda p: p["adp_surplus"])[:15]

    with_delta = [p for p in players if p.get("adp_delta") is not None]
    adp_risers = sorted(
        [p for p in with_delta if float(p["adp_delta"]) >= 3.0],
        key=lambda p: float(p["adp_delta"]),
        reverse=True,
    )[:12]
    adp_fallers = sorted(
        [p for p in with_delta if float(p["adp_delta"]) <= -3.0],
        key=lambda p: float(p["adp_delta"]),
    )[:12]

    # Projection spread across systems when 2+ systems exist
    system_names = [s for s in systems_info.keys()]
    high_variance: List[Dict[str, Any]] = []
    if len(system_names) >= 2:
        per_system_dollars: Dict[str, Dict[int, float]] = {}
        for sname in system_names:
            val_res = compute_roto_valuations(conn, source=sname, projection_season=target_season)
            per_system_dollars[sname] = {p["player_id"]: p["dollars"] for p in val_res["players"]}

        for p in players:
            pid = p["player_id"]
            sys_vals = {
                sname: per_system_dollars[sname][pid]
                for sname in system_names
                if pid in per_system_dollars[sname]
            }
            if len(sys_vals) >= 2:
                vals = list(sys_vals.values())
                spread = round(max(vals) - min(vals), 1)
                if spread >= 2.0:
                    high_variance.append(
                        {
                            "player_id": pid,
                            "name": p["name"],
                            "team": p["team"],
                            "primary_pos": p["primary_pos"],
                            "player_type": p["player_type"],
                            "consensus_dollars": p["dollars"],
                            "min_system_dollars": min(vals),
                            "max_system_dollars": max(vals),
                            "spread_dollars": spread,
                            "system_dollars": sys_vals,
                            "adp": p.get("adp"),
                            "adp_surplus": p.get("adp_surplus"),
                        }
                    )
        high_variance.sort(key=lambda x: x["spread_dollars"], reverse=True)

    return {
        "projection_season": target_season,
        "systems": list(systems_info.values()),
        "consensus_weights": weights,
        "top_sleepers": sleepers,
        "top_busts": busts,
        "adp_risers": adp_risers,
        "adp_fallers": adp_fallers,
        "high_variance": high_variance[:30],
    }


def _finalize_breakout_archetypes(
    base_archetypes: List[str],
    score: float,
    age: Optional[int],
    adp: Optional[float],
    dollars: float,
) -> List[str]:
    out = list(base_archetypes)
    if (
        score >= 6.0
        and (adp is None or float(adp) >= 200.0 or dollars <= 8.0)
        and (
            (age is not None and int(age) <= 26)
            or "skill_jump" in out
            or "tools_stuff" in out
        )
    ):
        if "deep_stash" not in out:
            out.append("deep_stash")
    return out


def _compute_breakout_signals_map(
    conn: sqlite3.Connection,
    active_season: int,
    player_type: Optional[str] = None,
) -> Tuple[int, Optional[int], Dict[Tuple[int, str], Dict[str, Any]]]:
    where_pt = " AND s.player_type = ?" if player_type else ""
    params_cur: Tuple[Any, ...] = (active_season, player_type) if player_type else (active_season,)
    stats_rows = conn.execute(
        f"""
        SELECT s.*, p.name, p.team, p.positions, p.primary_pos, p.age, p.adp
        FROM baseball_season_stats s
        JOIN baseball_players p ON p.id = s.player_id
        WHERE s.season = ?{where_pt}
        """,
        params_cur,
    ).fetchall()
    cur_season = active_season
    if not stats_rows:
        max_row = conn.execute(
            f"SELECT MAX(season) AS s FROM baseball_season_stats WHERE 1=1{' AND player_type = ?' if player_type else ''}",
            (player_type,) if player_type else (),
        ).fetchone()
        if max_row and max_row["s"] is not None:
            cur_season = int(max_row["s"])
            params_fb: Tuple[Any, ...] = (cur_season, player_type) if player_type else (cur_season,)
            stats_rows = conn.execute(
                f"""
                SELECT s.*, p.name, p.team, p.positions, p.primary_pos, p.age, p.adp
                FROM baseball_season_stats s
                JOIN baseball_players p ON p.id = s.player_id
                WHERE s.season = ?{where_pt}
                """,
                params_fb,
            ).fetchall()

    prev_season_val: Optional[int] = None
    prev_by_key: Dict[Tuple[int, str], Dict[str, Any]] = {}
    if cur_season > 2015:
        params_prev: Tuple[Any, ...] = (cur_season - 1, player_type) if player_type else (cur_season - 1,)
        prev_rows = conn.execute(
            f"SELECT * FROM baseball_season_stats WHERE season = ?{' AND player_type = ?' if player_type else ''}",
            params_prev,
        ).fetchall()
        if prev_rows:
            prev_season_val = cur_season - 1
            for pr in prev_rows:
                prev_by_key[(int(pr["player_id"]), str(pr["player_type"]))] = dict(pr)

    signals: Dict[Tuple[int, str], Dict[str, Any]] = {}
    for row_obj in stats_rows:
        r = dict(row_obj)
        pid = int(r["player_id"])
        pt = str(r["player_type"])
        prev = prev_by_key.get((pid, pt)) or {}
        reasons: List[str] = []
        base_archetypes: List[str] = []
        deltas: Dict[str, Any] = {}

        if pt == "batter":
            pa = int(r.get("pa") or 0)
            if pa < 80:
                continue
            actual_woba = r.get("woba")
            if actual_woba is None and r.get("obp") is not None and r.get("slg") is not None:
                actual_woba = round(0.45 * float(r["obp"]) + 0.26 * float(r["slg"]), 3)
            xwoba = r.get("xwoba")
            xba = r.get("xba")
            avg = r.get("avg")
            ops = r.get("ops")
            barrel = r.get("barrel_pct")
            hh = r.get("hard_hit_pct")
            bat_speed = r.get("bat_speed")
            squared_up = r.get("squared_up_pct")
            sprint = r.get("sprint_speed")
            chase = r.get("chase_pct")
            z_con = r.get("z_contact_pct")
            k_pct = r.get("k_pct")
            if k_pct is None and pa > 0 and r.get("so") is not None:
                k_pct = round(float(r["so"]) / pa * 100.0, 1)

            diff = None
            score = 0.0
            if xwoba is not None and actual_woba is not None:
                diff = round(float(xwoba) - float(actual_woba), 3)
                score += diff * 450.0
                if diff >= 0.018:
                    reasons.append(f"xwOBA ({xwoba:.3f}) > wOBA ({actual_woba:.3f}) (+{diff:.3f})")
                elif diff <= -0.018:
                    reasons.append(f"wOBA ({actual_woba:.3f}) outran xwOBA ({xwoba:.3f}) ({diff:.3f})")
            elif xba is not None and avg is not None:
                diff = round(float(xba) - float(avg), 3)
                score += diff * 350.0
                if diff >= 0.015:
                    reasons.append(f"xBA ({xba:.3f}) > AVG ({avg:.3f})")
                elif diff <= -0.015:
                    reasons.append(f"AVG ({avg:.3f}) outran xBA ({xba:.3f})")

            if diff is not None and diff >= 0.015:
                base_archetypes.append("unlucky")

            if barrel is not None:
                if float(barrel) >= 11.0:
                    score += 8.0
                    reasons.append(f"Elite Barrel% ({barrel:.1f}%)")
                elif float(barrel) <= 4.5 and float(r.get("hr") or 0) >= 10:
                    score -= 7.0
                    reasons.append(f"Low Barrel% ({barrel:.1f}%) despite {int(r['hr'])} HR")
            if hh is not None and float(hh) >= 45.0:
                score += 5.0
                reasons.append(f"HardHit% {hh:.1f}%")

            has_skill_jump = False
            if prev and int(prev.get("pa") or 0) >= 60:
                if barrel is not None and prev.get("barrel_pct") is not None:
                    yb = round(float(barrel) - float(prev["barrel_pct"]), 1)
                    deltas["yoy_barrel"] = yb
                    if yb >= 2.5:
                        score += 7.0
                        has_skill_jump = True
                        reasons.append(f"YoY Barrel% +{yb:.1f}%")
                    elif yb <= -3.0:
                        score -= 5.0
                        reasons.append(f"YoY Barrel% {yb:.1f}%")
                if bat_speed is not None and prev.get("bat_speed") is not None:
                    ybs = round(float(bat_speed) - float(prev["bat_speed"]), 1)
                    deltas["yoy_bat_speed"] = ybs
                    if ybs >= 1.2:
                        score += 6.0
                        has_skill_jump = True
                        reasons.append(f"YoY Bat Speed +{ybs:.1f} mph")
                    elif ybs <= -1.5:
                        score -= 5.0
                        reasons.append(f"YoY Bat Speed {ybs:.1f} mph")
                prev_k = prev.get("k_pct")
                if prev_k is None and prev.get("so") is not None and int(prev.get("pa") or 0) > 0:
                    prev_k = round(float(prev["so"]) / int(prev["pa"]) * 100.0, 1)
                if k_pct is not None and prev_k is not None:
                    yk = round(float(k_pct) - float(prev_k), 1)
                    deltas["yoy_k_pct"] = yk
                    if yk <= -3.0:
                        score += 6.0
                        has_skill_jump = True
                        reasons.append(f"Cut K% {yk:.1f}% YoY")
                    elif yk >= 4.0:
                        score -= 5.0
                        reasons.append(f"K% spike +{yk:.1f}% YoY")

            h2_pa = int(r.get("h2_pa") or 0)
            h2_ops = r.get("h2_ops")
            if h2_pa >= 80 and h2_ops is not None and ops is not None:
                h2_ops_delta = round(float(h2_ops) - float(ops), 3)
                deltas["h2_ops_delta"] = h2_ops_delta
                if h2_ops_delta >= 0.060:
                    score += 6.0
                    has_skill_jump = True
                    reasons.append(f"2H surge .{int(round(float(h2_ops) * 1000)):03d} OPS (+{h2_ops_delta:.3f})")

            has_tools = False
            if bat_speed is not None and float(bat_speed) >= 74.5:
                score += 5.0
                has_tools = True
                reasons.append(f"Bat Speed {float(bat_speed):.1f} mph")
            if squared_up is not None and float(squared_up) >= 28.0 and bat_speed is not None and float(bat_speed) >= 71.5:
                score += 4.0
                reasons.append(f"Squared-Up {float(squared_up):.1f}%")
            if sprint is not None and float(sprint) >= 28.8:
                score += 4.0
                has_tools = True
                reasons.append(f"Elite Sprint Speed ({float(sprint):.1f} ft/s)")
            if chase is not None and z_con is not None and float(chase) <= 24.0 and float(z_con) >= 86.0:
                score += 4.0
                reasons.append("Plus plate discipline")

            if barrel is not None and float(barrel) >= 12.0:
                has_tools = True

            if r.get("age") is not None and int(r["age"]) <= 25 and score > 0:
                score += 4.0
                reasons.append(f"Prime upside age ({int(r['age'])})")

            if has_skill_jump:
                base_archetypes.append("skill_jump")
            if has_tools:
                base_archetypes.append("tools_stuff")

            signal = "Buy Low" if score >= 8.0 else ("Sell High" if score <= -8.0 else "Neutral")
            signals[(pid, "batter")] = {
                "player_id": pid,
                "name": r["name"],
                "team": r["team"],
                "positions": r.get("positions") or r["primary_pos"],
                "primary_pos": r["primary_pos"],
                "player_type": "batter",
                "age": r.get("age"),
                "adp": r.get("adp"),
                "signal": signal,
                "breakout_score": round(score, 1),
                "actual_metric": round(float(actual_woba), 3) if actual_woba is not None else None,
                "expected_metric": round(float(xwoba), 3) if xwoba is not None else None,
                "luck_diff": diff,
                "base_archetypes": base_archetypes,
                "deltas": deltas,
                "reasons": reasons,
                "statcast": {
                    "xba": xba,
                    "xslg": r.get("xslg"),
                    "xwoba": xwoba,
                    "barrel_pct": barrel,
                    "hard_hit_pct": hh,
                    "avg_ev": r.get("avg_ev"),
                    "bat_speed": bat_speed,
                    "squared_up_pct": squared_up,
                    "sprint_speed": sprint,
                    "chase_pct": chase,
                    "z_contact_pct": z_con,
                    "h2_ops": h2_ops,
                    "h2_pa": r.get("h2_pa"),
                },
                "actual_stats": {
                    "pa": pa,
                    "hr": r.get("hr"),
                    "r": r.get("r"),
                    "rbi": r.get("rbi"),
                    "sb": r.get("sb"),
                    "avg": r.get("avg"),
                    "ops": ops,
                    "woba": actual_woba,
                },
            }
        else:
            ip = float(r.get("ip") or 0)
            if ip < 35.0:
                continue
            era = r.get("era")
            xera = r.get("xera") or r.get("xfip") or r.get("fip")
            diff = None
            score = 0.0
            if era is not None and xera is not None:
                diff = round(float(era) - float(xera), 2)
                score += diff * 18.0
                if diff >= 0.45:
                    reasons.append(f"ERA ({era:.2f}) higher than xERA ({xera:.2f}) (+{diff:.2f} unlucky)")
                elif diff <= -0.45:
                    reasons.append(f"ERA ({era:.2f}) much lower than xERA ({xera:.2f}) ({diff:.2f} lucky)")
            if diff is not None and diff >= 0.40:
                base_archetypes.append("unlucky")

            k_bb = r.get("k_bb_pct")
            if k_bb is not None:
                if float(k_bb) >= 18.0:
                    score += 6.0
                    reasons.append(f"Strong K-BB% ({k_bb:.1f}%)")
                elif float(k_bb) <= 9.0:
                    score -= 6.0
                    reasons.append(f"Thin K-BB% ({k_bb:.1f}%)")
            barrel = r.get("barrel_pct")
            if barrel is not None and float(barrel) <= 5.5:
                score += 4.0
                reasons.append(f"Suppresses barrels ({barrel:.1f}%)")

            fb_velo = r.get("fb_velo")
            whiff = r.get("whiff_pct")
            csw = r.get("csw_pct")
            stuff = r.get("stuff_plus")

            has_skill_jump = False
            if prev and float(prev.get("ip") or 0) >= 25.0:
                if fb_velo is not None and prev.get("fb_velo") is not None:
                    yv = round(float(fb_velo) - float(prev["fb_velo"]), 1)
                    deltas["yoy_velo"] = yv
                    if yv >= 1.0:
                        score += 7.0
                        has_skill_jump = True
                        reasons.append(f"FB Velo +{yv:.1f} mph YoY")
                    elif yv <= -1.2:
                        score -= 7.0
                        reasons.append(f"FB Velo {yv:.1f} mph YoY")
                if k_bb is not None and prev.get("k_bb_pct") is not None:
                    ykbb = round(float(k_bb) - float(prev["k_bb_pct"]), 1)
                    deltas["yoy_k_bb"] = ykbb
                    if ykbb >= 3.0:
                        score += 7.0
                        has_skill_jump = True
                        reasons.append(f"K-BB% +{ykbb:.1f}% YoY")
                    elif ykbb <= -3.5:
                        score -= 6.0
                        reasons.append(f"K-BB% {ykbb:.1f}% YoY")

            h2_ip = float(r.get("h2_ip") or 0)
            h2_era = r.get("h2_era")
            if h2_ip >= 25.0 and h2_era is not None and era is not None:
                h2_era_delta = round(float(era) - float(h2_era), 2)
                deltas["h2_era_delta"] = h2_era_delta
                if h2_era_delta >= 0.60 and float(h2_era) <= 3.40:
                    score += 6.0
                    has_skill_jump = True
                    reasons.append(f"2H surge {float(h2_era):.2f} ERA")

            has_tools = False
            if whiff is not None and float(whiff) >= 29.0:
                score += 5.0
                has_tools = True
                reasons.append(f"Whiff% {float(whiff):.1f}%")
            if stuff is not None and float(stuff) >= 110:
                score += 6.0
                has_tools = True
                reasons.append(f"Stuff+ {int(round(float(stuff)))}")
            if csw is not None and float(csw) >= 30.0:
                score += 5.0
                has_tools = True
                reasons.append(f"CSW% {float(csw):.1f}%")
            if fb_velo is not None and float(fb_velo) >= 96.0:
                score += 3.0
                has_tools = True
                reasons.append(f"Gas {float(fb_velo):.1f} mph")

            if has_skill_jump:
                base_archetypes.append("skill_jump")
            if has_tools:
                base_archetypes.append("tools_stuff")

            signal = "Buy Low" if score >= 8.0 else ("Sell High" if score <= -8.0 else "Neutral")
            signals[(pid, "pitcher")] = {
                "player_id": pid,
                "name": r["name"],
                "team": r["team"],
                "positions": r.get("positions") or r["primary_pos"],
                "primary_pos": r["primary_pos"],
                "player_type": "pitcher",
                "age": r.get("age"),
                "adp": r.get("adp"),
                "signal": signal,
                "breakout_score": round(score, 1),
                "actual_metric": round(float(era), 2) if era is not None else None,
                "expected_metric": round(float(xera), 2) if xera is not None else None,
                "luck_diff": diff,
                "base_archetypes": base_archetypes,
                "deltas": deltas,
                "reasons": reasons,
                "statcast": {
                    "xera": r.get("xera"),
                    "fip": r.get("fip"),
                    "xfip": r.get("xfip"),
                    "k_bb_pct": k_bb,
                    "barrel_pct": barrel,
                    "hard_hit_pct": r.get("hard_hit_pct"),
                    "fb_velo": fb_velo,
                    "whiff_pct": whiff,
                    "csw_pct": csw,
                    "stuff_plus": stuff,
                    "h2_era": h2_era,
                    "h2_ip": r.get("h2_ip"),
                },
                "actual_stats": {
                    "ip": ip,
                    "w": r.get("w"),
                    "sv": r.get("sv"),
                    "k": r.get("k"),
                    "era": era,
                    "whip": r.get("whip"),
                },
            }

    return cur_season, prev_season_val, signals


def compute_breakout_radar(
    conn: sqlite3.Connection,
    player_type: str = "batter",
    archetype: str = "all",
    draft_id: Optional[int] = None,
) -> Dict[str, Any]:
    settings = get_league_settings(conn)
    draft = resolve_draft(conn, draft_id)
    active_season = int(settings["active_season"])
    valuations = compute_roto_valuations(conn, source="consensus", draft_id=draft["id"])
    val_map = {(p["player_id"], p["player_type"]): p for p in valuations["players"]}
    exp_total, exp_map = _load_exposure_map(conn, include_archived=False)
    adp_delta_map = _load_adp_delta_map(conn)
    players_roster_map = {
        int(r["id"]): dict(r)
        for r in conn.execute(
            "SELECT id, roster_status, roster_status_desc, role_tag, platoon_note FROM baseball_players"
        ).fetchall()
    }
    picks_map = {
        int(r["player_id"]): str(r["status"] or "available")
        for r in conn.execute(
            "SELECT player_id, status FROM baseball_draft_picks WHERE draft_id = ?",
            (draft["id"],),
        ).fetchall()
    }

    cur_season, prev_season_val, signals_map = _compute_breakout_signals_map(
        conn, active_season, player_type=player_type
    )

    candidates: List[Dict[str, Any]] = []
    for (pid, pt), bk in signals_map.items():
        val_row = val_map.get((pid, pt))
        p_roster = players_roster_map.get(pid, {})
        dollars = float(val_row["dollars"]) if val_row else 0.0
        adp = val_row.get("adp") if val_row and val_row.get("adp") is not None else bk.get("adp")
        if adp is not None and float(adp) >= 900:
            adp = None
        exp_info = exp_map.get(pid)
        archetypes = _finalize_breakout_archetypes(
            bk["base_archetypes"],
            bk["breakout_score"],
            bk.get("age"),
            adp,
            dollars,
        )
        candidates.append(
            {
                "player_id": pid,
                "name": bk["name"],
                "team": bk["team"],
                "positions": (val_row.get("positions") if val_row else None) or bk["positions"],
                "primary_pos": bk["primary_pos"],
                "player_type": pt,
                "age": bk.get("age"),
                "signal": bk["signal"],
                "breakout_score": bk["breakout_score"],
                "dollars": dollars,
                "adp": adp,
                "adp_delta": (val_row.get("adp_delta") if val_row else None) or (adp_delta_map.get(pid) or {}).get("adp_delta"),
                "roster_status": (val_row.get("roster_status") if val_row else None) or str(p_roster.get("roster_status") or ""),
                "roster_status_desc": (val_row.get("roster_status_desc") if val_row else None) or str(p_roster.get("roster_status_desc") or ""),
                "derived_role": (val_row.get("derived_role") if val_row else None) or str(p_roster.get("role_tag") or ""),
                "platoon_note": (val_row.get("platoon_note") if val_row else None) or str(p_roster.get("platoon_note") or ""),
                "actual_metric": bk["actual_metric"],
                "expected_metric": bk["expected_metric"],
                "luck_diff": bk["luck_diff"],
                "overall_rank": int(val_row["overall_rank"]) if val_row else 0,
                "rank_vs_adp": val_row.get("rank_vs_adp") if val_row else None,
                "proj_stats": dict(val_row.get("stats") or {}) if val_row else {},
                "draft_status": val_row.get("draft_status") if val_row else picks_map.get(pid, "available"),
                "exposure_count": exp_info["count"] if exp_info else 0,
                "exposure_total_drafts": exp_total,
                "exposure_pct": exp_info["pct"] if exp_info else 0.0,
                "owned_draft_names": list(exp_info["draft_names"]) if exp_info else [],
                "statcast": bk["statcast"],
                "actual_stats": bk["actual_stats"],
                "reasons": bk["reasons"],
                "archetypes": archetypes,
                "deltas": bk["deltas"],
            }
        )

    buy_pool = [c for c in candidates if c["signal"] == "Buy Low"]
    archetype_clean = (archetype or "all").lower().strip()
    archetype_counts = {
        "all": len(buy_pool),
        "skill_jump": sum(1 for c in buy_pool if "skill_jump" in c["archetypes"]),
        "unlucky": sum(1 for c in buy_pool if "unlucky" in c["archetypes"]),
        "tools_stuff": sum(1 for c in buy_pool if "tools_stuff" in c["archetypes"]),
        "deep_stash": sum(1 for c in buy_pool if "deep_stash" in c["archetypes"]),
    }

    if archetype_clean != "all":
        filtered_buy = [c for c in candidates if c["breakout_score"] > 0 and archetype_clean in c["archetypes"]]
        filtered_scatter = [c for c in candidates if archetype_clean in c["archetypes"]]
    else:
        filtered_buy = buy_pool
        filtered_scatter = candidates

    buy_low = sorted(filtered_buy, key=lambda x: x["breakout_score"], reverse=True)[:100]
    sell_high = sorted([c for c in candidates if c["signal"] == "Sell High"], key=lambda x: x["breakout_score"])[:50]
    scatter_points = sorted(filtered_scatter, key=lambda x: x["dollars"], reverse=True)[:150]

    return {
        "season": cur_season,
        "prev_season": prev_season_val,
        "player_type": player_type,
        "archetype_counts": archetype_counts,
        "buy_low": buy_low,
        "sell_high": sell_high,
        "scatter_points": scatter_points,
    }


def snake_pick_for_slot(round_num: int, slot: int, num_teams: int) -> int:
    if round_num % 2 == 1:
        return (round_num - 1) * num_teams + slot
    return (round_num - 1) * num_teams + (num_teams - slot + 1)


def slot_for_overall_pick(pick: int, num_teams: int) -> Tuple[int, int]:
    safe_pick = max(1, pick)
    rnd = ((safe_pick - 1) // num_teams) + 1
    pos_in_round = ((safe_pick - 1) % num_teams) + 1
    slot = pos_in_round if (rnd % 2 == 1) else (num_teams - pos_in_round + 1)
    return rnd, slot


def compute_draft_board(
    conn: sqlite3.Connection,
    source: str = "consensus",
    draft_id: Optional[int] = None,
) -> Dict[str, Any]:
    settings = get_league_settings(conn)
    draft = resolve_draft(conn, draft_id)
    num_teams = int(draft["num_teams"])
    draft_type = str(draft.get("draft_type") or "snake")
    draft_rounds = int(draft.get("draft_rounds") or 50)
    draft_slot = max(1, min(num_teams, int(draft.get("draft_slot") or 8)))
    total_picks = num_teams * draft_rounds
    current_pick = max(1, min(total_picks, int(draft.get("current_pick") or 1)))
    min_ip = int(settings.get("min_ip") if settings.get("min_ip") is not None else 950)
    bench_capacity = int(settings.get("bench_slots") if settings.get("bench_slots") is not None else 27)
    budget = int(settings["budget"])
    roster_slots = settings["roster_slots"]
    hitting_cats = [c.upper() for c in settings["hitting_categories"]]
    pitching_cats = [c.upper() for c in settings["pitching_categories"]]

    current_round, on_clock_slot = slot_for_overall_pick(current_pick, num_teams)
    is_my_turn = on_clock_slot == draft_slot

    next_my_picks: List[Dict[str, int]] = []
    for rnd in range(current_round, draft_rounds + 1):
        pk = snake_pick_for_slot(rnd, draft_slot, num_teams)
        if pk >= current_pick:
            next_my_picks.append({"round": rnd, "pick": pk, "picks_away": pk - current_pick})
            if len(next_my_picks) >= 6:
                break

    picks_until_my_turn = next_my_picks[0]["picks_away"] if next_my_picks else 0
    survival_pick = (
        next_my_picks[1]["pick"]
        if (is_my_turn and len(next_my_picks) > 1)
        else (next_my_picks[0]["pick"] if next_my_picks else total_picks)
    )

    valuations = compute_roto_valuations(conn, source=source, draft_id=draft["id"])
    players = valuations["players"]
    player_by_id = {p["player_id"]: p for p in players}

    my_team = [p for p in players if p["draft_status"] == "my_team"]
    drafted_others = [p for p in players if p["draft_status"] == "drafted"]
    available_players = [p for p in players if p["draft_status"] == "available"]
    targets = sorted(
        [p for p in available_players if p["tag"] in ("target", "sleeper")],
        key=lambda p: (
            p.get("queue_order") if p.get("queue_order") is not None else 999999,
            p["overall_rank"] or 999999,
        ),
    )

    spent = round(sum(float(p.get("drafted_price") or 0.0) for p in my_team), 1)
    remaining_budget = round(max(0.0, float(budget) - spent), 1)

    slot_order = ["C", "1B", "2B", "3B", "SS", "MI", "CI", "OF", "UTIL", "SP", "RP", "P"]
    active_capacity = sum(int(roster_slots.get(k, 0)) for k in slot_order)
    total_spots = active_capacity + bench_capacity
    filled_spots = len(my_team)
    open_spots = max(0, total_spots - filled_spots)
    max_bid = round(max(0.0, remaining_budget - max(0, open_spots - 1) * 1.0), 1)

    # Place strongest players (by total_z) into the active 23 lineup first, overflow into Bench (27)
    slot_buckets: Dict[str, List[Dict[str, Any]]] = {
        k: [] for k in slot_order if int(roster_slots.get(k, 0)) > 0
    }
    my_team_ranked = sorted(my_team, key=lambda p: (p["total_z"], p["dollars"]), reverse=True)
    unplaced: List[Dict[str, Any]] = []

    def _can_fit(player: Dict[str, Any], slot: str) -> bool:
        elig = [
            pos.strip().upper()
            for pos in (player["positions"] or player["primary_pos"]).split("/")
            if pos.strip()
        ]
        if slot in elig:
            return True
        if slot == "MI" and any(pos in ("2B", "SS") for pos in elig):
            return True
        if slot == "CI" and any(pos in ("1B", "3B") for pos in elig):
            return True
        if slot == "UTIL" and player["player_type"] == "batter":
            return True
        if slot == "P" and player["player_type"] == "pitcher":
            return True
        return False

    for p in my_team_ranked:
        explicit = (p.get("roster_slot") or "").upper()
        if explicit in slot_buckets and len(slot_buckets[explicit]) < int(roster_slots.get(explicit, 0)):
            slot_buckets[explicit].append(p)
        else:
            unplaced.append(p)

    bench_players: List[Dict[str, Any]] = []
    for p in unplaced:
        placed = False
        for slot in slot_buckets:
            if len(slot_buckets[slot]) < int(roster_slots.get(slot, 0)) and _can_fit(p, slot):
                slot_buckets[slot].append(p)
                placed = True
                break
        if not placed:
            bench_players.append(p)

    active_players: List[Dict[str, Any]] = []
    for slot in slot_buckets:
        active_players.extend(slot_buckets[slot])

    active_filled = len(active_players)
    bench_filled = len(bench_players)

    slots_out = [
        {
            "slot": slot,
            "capacity": int(roster_slots.get(slot, len(plist))),
            "filled": len(plist),
            "players": plist,
        }
        for slot, plist in slot_buckets.items()
    ]

    # Projected team category standings computed on Active Starters only
    active_bats = [p for p in active_players if p["player_type"] == "batter"]
    active_pits = [p for p in active_players if p["player_type"] == "pitcher"]

    my_bats = [p for p in my_team if p["player_type"] == "batter"]
    my_pits = [p for p in my_team if p["player_type"] == "pitcher"]
    active_ip = round(sum(float(p["stats"].get("ip") or 0.0) for p in active_pits), 1)
    total_roster_ip = round(sum(float(p["stats"].get("ip") or 0.0) for p in my_pits), 1)

    hitter_spots_per_team = max(1, sum(int(roster_slots.get(k, 0)) for k in HITTER_SLOT_KEYS))
    pitcher_spots_per_team = max(1, sum(int(roster_slots.get(k, 0)) for k in PITCHER_SLOT_KEYS))

    pool_bats = [p for p in players if p["player_type"] == "batter"][: num_teams * hitter_spots_per_team]
    pool_pits = [p for p in players if p["player_type"] == "pitcher"][: num_teams * pitcher_spots_per_team]

    standings: List[Dict[str, Any]] = []

    def _agg_hitting(group: List[Dict[str, Any]], cat: str) -> float:
        if not group:
            return 0.0
        if cat == "AVG":
            ab = sum(float(p["stats"].get("ab") or 0) for p in group)
            h = sum(float(p["stats"].get("h") or 0) for p in group)
            return round(h / ab, 3) if ab > 0 else 0.0
        if cat == "OBP":
            pa = sum(float(p["stats"].get("pa") or 0) for p in group)
            num = sum((float(p["stats"].get("obp") or 0)) * float(p["stats"].get("pa") or 0) for p in group)
            return round(num / pa, 3) if pa > 0 else 0.0
        if cat == "SLG":
            ab = sum(float(p["stats"].get("ab") or 0) for p in group)
            num = sum((float(p["stats"].get("slg") or 0)) * float(p["stats"].get("ab") or 0) for p in group)
            return round(num / ab, 3) if ab > 0 else 0.0
        if cat == "OPS":
            pa = sum(float(p["stats"].get("pa") or 0) for p in group)
            num = sum((float(p["stats"].get("ops") or 0)) * float(p["stats"].get("pa") or 0) for p in group)
            return round(num / pa, 3) if pa > 0 else 0.0
        return round(sum(float(p["stats"].get(cat.lower()) or 0) for p in group), 1)

    def _agg_pitching(group: List[Dict[str, Any]], cat: str) -> float:
        if not group:
            return 0.0
        if cat == "ERA":
            ip = sum(float(p["stats"].get("ip") or 0) for p in group)
            er = sum(float(p["stats"].get("er") or 0) for p in group)
            return round(er * 9.0 / ip, 2) if ip > 0 else 0.0
        if cat == "WHIP":
            ip = sum(float(p["stats"].get("ip") or 0) for p in group)
            br = sum(float(p["stats"].get("hits_allowed") or 0) + float(p["stats"].get("bb_allowed") or 0) for p in group)
            return round(br / ip, 2) if ip > 0 else 0.0
        if cat == "K9":
            ip = sum(float(p["stats"].get("ip") or 0) for p in group)
            k = sum(float(p["stats"].get("k") or 0) for p in group)
            return round(k * 9.0 / ip, 2) if ip > 0 else 0.0
        if cat == "SV+HLD":
            return round(sum(float(p["stats"].get("sv") or 0) + float(p["stats"].get("hld") or 0) for p in group), 1)
        key = "k" if cat in ("SO", "K") else cat.lower()
        return round(sum(float(p["stats"].get(key) or 0) for p in group), 1)

    for cat in hitting_cats:
        is_rate = cat in RATE_CATS_HITTING
        team_v = _agg_hitting(active_bats, cat)
        if is_rate:
            target_v = round(_agg_hitting(pool_bats, cat) * 1.03, 3)
            pct = round((team_v / target_v) * 100.0, 1) if (target_v > 0 and team_v > 0) else 0.0
        else:
            avg_per_team = _agg_hitting(pool_bats, cat) / max(num_teams, 1)
            target_v = round(avg_per_team * 1.12, 1)
            pct = round((team_v / target_v) * 100.0, 1) if target_v > 0 else 0.0
        standings.append(
            {
                "category": cat,
                "group": "Hitting",
                "team_value": team_v,
                "target_value": target_v,
                "pct_of_target": min(150.0, pct),
                "is_rate": is_rate,
                "lower_is_better": False,
            }
        )

    for cat in pitching_cats:
        is_rate = cat in RATE_CATS_PITCHING
        low_better = cat in LOWER_IS_BETTER
        team_v = _agg_pitching(active_pits, cat)
        if is_rate:
            base_v = _agg_pitching(pool_pits, cat)
            target_v = round(base_v * (0.92 if low_better else 1.05), 2)
            if team_v <= 0 or target_v <= 0:
                pct = 0.0
            elif low_better:
                pct = round((target_v / team_v) * 100.0, 1)
            else:
                pct = round((team_v / target_v) * 100.0, 1)
        else:
            avg_per_team = _agg_pitching(pool_pits, cat) / max(num_teams, 1)
            target_v = round(avg_per_team * 1.12, 1)
            pct = round((team_v / target_v) * 100.0, 1) if target_v > 0 else 0.0
        standings.append(
            {
                "category": cat,
                "group": "Pitching",
                "team_value": team_v,
                "target_value": target_v,
                "pct_of_target": min(150.0, pct),
                "is_rate": is_rate,
                "lower_is_better": low_better,
            }
        )

    # NFBC Draft Champions Depth Checks (No FAAB / 50-Round Guidelines)
    def _has_pos(player: Dict[str, Any], opts: Tuple[str, ...]) -> bool:
        toks = {x.strip().upper() for x in (player["positions"] or player["primary_pos"]).split("/") if x.strip()}
        return bool(toks & set(opts))

    c_cnt = sum(1 for p in my_bats if _has_pos(p, ("C",)))
    mi_cnt = sum(1 for p in my_bats if _has_pos(p, ("2B", "SS", "MI")))
    ci_cnt = sum(1 for p in my_bats if _has_pos(p, ("1B", "3B", "CI")))
    of_cnt = sum(1 for p in my_bats if _has_pos(p, ("OF",)))
    sp_cnt = sum(
        1
        for p in my_pits
        if p["primary_pos"] == "SP" or float(p["stats"].get("gs") or 0) >= 5 or float(p["stats"].get("ip") or 0) >= 95
    )
    rp_cnt = len(my_pits) - sp_cnt

    scale = max(0.5, total_spots / 50.0)

    def _depth_item(label: str, cur: int, tmin: int, tmax: int, note: str = "") -> Dict[str, Any]:
        status = "ok" if tmin <= cur <= tmax else ("low" if cur < tmin else "warn")
        return {"label": label, "current": cur, "target_min": tmin, "target_max": tmax, "status": status, "note": note}

    depth_checks = [
        _depth_item("Hitters", len(my_bats), round(26 * scale), round(29 * scale), "DC target ~26-29"),
        _depth_item("Pitchers", len(my_pits), round(21 * scale), round(24 * scale), "DC target ~21-24"),
        _depth_item("Catchers (C)", c_cnt, 3 if total_spots >= 40 else 2, 4 if total_spots >= 40 else 3, "No FAAB backup"),
        _depth_item("Middle Inf", mi_cnt, 4 if total_spots >= 40 else 3, 7, "2B / SS coverage"),
        _depth_item("Corner Inf", ci_cnt, 4 if total_spots >= 40 else 3, 7, "1B / 3B coverage"),
        _depth_item("Outfield", of_cnt, 8 if total_spots >= 40 else 6, 12, "5 active + reserves"),
        _depth_item("Starters (SP)", sp_cnt, 12 if total_spots >= 40 else 6, 16, "950 IP depth"),
        _depth_item("Relievers (RP)", rp_cnt, 5 if total_spots >= 40 else 3, 10, "Saves / ratio help"),
    ]

    # Best Available with ADP fall & next-turn survival indicator
    best_available: List[Dict[str, Any]] = []
    for p in available_players[:150]:
        adp = p.get("adp")
        fall = round(float(current_pick) - float(adp), 1) if (adp is not None and float(adp) > 0) else None
        likely_gone = bool(adp is not None and float(adp) > 0 and float(adp) < float(survival_pick))
        best_available.append(
            {
                **p,
                "fall_from_adp": fall,
                "likely_gone_before_next": likely_gone,
            }
        )

    # On-the-Clock Pick Recommender + Live What-If 5x5 Category Deltas
    scarcity_list = valuations.get("positional_scarcity") or []
    scarcity_by_pos = {str(s["position"]).upper(): s for s in scarcity_list}
    open_slot_keys = [
        slot
        for slot in slot_buckets
        if len(slot_buckets[slot]) < int(roster_slots.get(slot, 0))
    ]
    need_weights: Dict[str, float] = {}
    if len(my_team) >= 2:
        for st in standings:
            need_weights[st["category"]] = min(1.8, max(0.0, (100.0 - float(st["pct_of_target"])) / 40.0))

    standings_by_cat = {st["category"]: st["team_value"] for st in standings}
    rec_pool = [
        p
        for p in available_players[:80]
        if not is_il_status(p.get("roster_status")) and (p.get("tag") or "").lower() != "avoid"
    ]
    if not rec_pool:
        rec_pool = [p for p in available_players[:40] if not is_il_status(p.get("roster_status"))]

    scored_recs: List[Tuple[float, Dict[str, Any]]] = []
    for p in rec_pool[:60]:
        reasons: List[str] = []
        adp_v = p.get("adp")
        fall_v = round(float(current_pick) - float(adp_v), 1) if (adp_v is not None and float(adp_v) > 0) else None
        likely_gone_v = bool(adp_v is not None and float(adp_v) > 0 and float(adp_v) < float(survival_pick))

        score = float(p.get("total_z") or 0.0) * 2.2
        if fall_v is not None:
            score += max(-3.0, min(5.0, fall_v / 6.0))
            if fall_v >= 6.0:
                reasons.append(f"Falling {int(round(fall_v))} picks past ADP")

        # Open slot & scarcity cliff bonus
        fits_open = [sl for sl in open_slot_keys if _can_fit(p, sl)]
        if fits_open:
            score += 3.5
            elig_toks = [x.strip().upper() for x in (p["positions"] or p["primary_pos"]).split("/") if x.strip()]
            best_sc = max(
                (scarcity_by_pos[tok] for tok in elig_toks if tok in scarcity_by_pos),
                key=lambda s: float(s.get("drop_to_next_turn_z") or 0.0),
                default=None,
            )
            if best_sc and best_sc.get("scarcity_tier") in ("critical", "high") and float(best_sc.get("drop_to_next_turn_z") or 0.0) >= 1.0:
                cliff_val = float(best_sc["drop_to_next_turn_z"])
                score += min(4.5, cliff_val * 1.5)
                reasons.append(f"Fills open {fits_open[0]} (-{cliff_val:.1f}Z cliff)")
            else:
                reasons.append(f"Fills open {fits_open[0]} slot")

        # Team category needs
        z_by_cat = p.get("z_by_cat") or {}
        if need_weights and z_by_cat:
            need_score = sum(float(z_by_cat.get(c, 0.0)) * need_weights.get(c, 0.0) for c in z_by_cat)
            score += need_score * 0.45
            weak_boosted = [
                c
                for c in z_by_cat
                if need_weights.get(c, 0.0) >= 0.6 and float(z_by_cat.get(c, 0.0)) >= 0.8
            ]
            if weak_boosted:
                reasons.append(f"Boosts need: {'/'.join(weak_boosted[:2])}")

        # Breakout & Exposure nudges
        bk_sig = p.get("breakout_signal") or ""
        bk_sc = float(p.get("breakout_score") or 0.0)
        if bk_sig == "Buy Low" and bk_sc >= 8.0:
            score += 2.2
            reasons.append(f"Buy-Low Breakout (+{int(round(bk_sc))})")
        elif bk_sig == "Sell High":
            score -= 1.5

        exp_tot = int(p.get("exposure_total_drafts") or 0)
        exp_pct = float(p.get("exposure_pct") or 0.0)
        if exp_tot >= 2 and exp_pct >= 40.0:
            score -= 2.0
        elif exp_tot >= 2 and int(p.get("exposure_count") or 0) == 0:
            score += 0.8
            reasons.append("0% DC Exposure")

        if likely_gone_v and len(reasons) < 3:
            reasons.append("Won't make next turn")

        # Exact What-If Category Deltas if added to active starters
        cat_deltas: Dict[str, float] = {}
        if p["player_type"] == "batter":
            sim_group = active_bats + [p]
            for cat in hitting_cats:
                prec = 3 if cat in RATE_CATS_HITTING else 1
                cat_deltas[cat] = round(_agg_hitting(sim_group, cat) - float(standings_by_cat.get(cat, 0.0)), prec)
        else:
            sim_group = active_pits + [p]
            for cat in pitching_cats:
                prec = 2 if cat in RATE_CATS_PITCHING else 1
                cat_deltas[cat] = round(_agg_pitching(sim_group, cat) - float(standings_by_cat.get(cat, 0.0)), prec)

        scored_recs.append(
            (
                score,
                {
                    **p,
                    "fall_from_adp": fall_v,
                    "likely_gone_before_next": likely_gone_v,
                    "rec_score": round(score, 2),
                    "fit_reasons": reasons[:3] or [f"BPA Total Z {p['total_z']:+.1f}"],
                    "category_deltas": cat_deltas,
                },
            )
        )

    scored_recs.sort(key=lambda x: x[0], reverse=True)
    recommendations = [item for _, item in scored_recs[:5]]

    # Draft pick log
    ds_rows = conn.execute(
        """
        SELECT * FROM baseball_draft_picks
        WHERE draft_id = ? AND status IN ('my_team', 'drafted')
        ORDER BY COALESCE(drafted_pick, 9999) DESC, COALESCE(draft_seq, 9999) DESC
        """,
        (draft["id"],),
    ).fetchall()
    pick_log: List[Dict[str, Any]] = []
    for r in ds_rows:
        pid = int(r["player_id"])
        pr = player_by_id.get(pid)
        if not pr:
            continue
        pk = int(r["drafted_pick"] or 0)
        rnd = int(r["drafted_round"] or (((pk - 1) // num_teams) + 1 if pk > 0 else 0))
        pick_log.append(
            {
                "seq": int(r["draft_seq"] or 0),
                "round": rnd,
                "pick": pk,
                "player_id": pid,
                "name": pr["name"],
                "team": pr["team"],
                "primary_pos": pr["primary_pos"],
                "player_type": pr["player_type"],
                "status": r["status"],
                "adp": pr.get("adp"),
                "overall_rank": pr["overall_rank"],
            }
        )

    # 50-Round Snake Pick Schedule for user's KDS draft slot
    used_my_ids: set[int] = set()
    by_round_explicit: Dict[int, Dict[str, Any]] = {}
    for p in my_team:
        dr = p.get("drafted_round")
        if dr and dr not in by_round_explicit:
            by_round_explicit[int(dr)] = p
            used_my_ids.add(p["player_id"])

    remaining_my = [p for p in my_team if p["player_id"] not in used_my_ids]
    my_picks_by_round: List[Dict[str, Any]] = []
    rem_idx = 0
    for rnd in range(1, draft_rounds + 1):
        sched = snake_pick_for_slot(rnd, draft_slot, num_teams)
        chosen = by_round_explicit.get(rnd)
        if chosen is None and rem_idx < len(remaining_my) and sched <= current_pick:
            chosen = remaining_my[rem_idx]
            rem_idx += 1
        my_picks_by_round.append(
            {
                "round": rnd,
                "scheduled_pick": sched,
                "player": chosen,
            }
        )

    return {
        "draft_id": draft["id"],
        "draft_name": draft["name"],
        "draft_status": draft["status"],
        "league_name": settings["name"],
        "num_teams": num_teams,
        "draft_type": draft_type,
        "draft_rounds": draft_rounds,
        "draft_slot": draft_slot,
        "current_pick": current_pick,
        "current_round": current_round,
        "total_picks": total_picks,
        "on_clock_slot": on_clock_slot,
        "is_my_turn": is_my_turn,
        "picks_until_my_turn": picks_until_my_turn,
        "next_my_picks": next_my_picks,
        "budget": budget,
        "spent": spent,
        "remaining_budget": remaining_budget,
        "total_roster_spots": total_spots,
        "filled_spots": filled_spots,
        "open_spots": open_spots,
        "active_capacity": active_capacity,
        "active_filled": active_filled,
        "bench_capacity": bench_capacity,
        "bench_filled": bench_filled,
        "min_ip": min_ip,
        "active_ip": active_ip,
        "total_roster_ip": total_roster_ip,
        "hitter_count": len(my_bats),
        "pitcher_count": len(my_pits),
        "max_bid": max_bid,
        "my_team": my_team,
        "bench_players": bench_players,
        "drafted_others": drafted_others,
        "targets": targets,
        "slots": slots_out,
        "category_standings": standings,
        "depth_checks": depth_checks,
        "best_available": best_available,
        "recommendations": recommendations,
        "pick_log": pick_log,
        "my_picks_by_round": my_picks_by_round,
        "positional_scarcity": valuations.get("positional_scarcity") or [],
    }


def compute_scratchpad(
    conn: sqlite3.Connection,
    source: str = "consensus",
    draft_id: Optional[int] = None,
) -> Dict[str, Any]:
    settings = get_league_settings(conn)
    draft = resolve_draft(conn, draft_id)
    num_teams = int(draft["num_teams"])
    draft_rounds = int(draft.get("draft_rounds") or 50)
    draft_slot = max(1, min(num_teams, int(draft.get("draft_slot") or 8)))
    total_picks = num_teams * draft_rounds
    current_pick = max(1, min(total_picks, int(draft.get("current_pick") or 1)))
    current_round, on_clock_slot = slot_for_overall_pick(current_pick, num_teams)
    is_my_turn = on_clock_slot == draft_slot

    upcoming: List[int] = []
    for rnd in range(current_round, draft_rounds + 1):
        pk = snake_pick_for_slot(rnd, draft_slot, num_teams)
        if pk >= current_pick:
            upcoming.append(pk)
            if len(upcoming) >= 2:
                break
    next_my_pick = upcoming[0] if upcoming else None
    survival_pick = upcoming[1] if (is_my_turn and len(upcoming) > 1) else (next_my_pick or total_picks)

    valuations = compute_roto_valuations(conn, source=source, draft_id=draft["id"])
    val_map = {p["player_id"]: p for p in valuations["players"]}
    statcast_map = _load_statcast_map(conn, int(settings["active_season"]))
    exp_total, exp_map = _load_exposure_map(conn, include_archived=False)

    tagged_rows = conn.execute(
        """
        SELECT d.player_id, d.tag, d.notes, d.queue_order,
               pk.status AS pk_status, pk.drafted_price AS pk_drafted_price,
               pk.drafted_round AS pk_drafted_round, pk.drafted_pick AS pk_drafted_pick,
               pk.roster_slot AS pk_roster_slot,
               p.mlbam_id, p.fangraphs_id, p.name, p.team, p.positions, p.primary_pos,
               p.player_type, p.age, p.adp, p.adp_min, p.adp_max
        FROM baseball_draft_state d
        JOIN baseball_players p ON p.id = d.player_id
        LEFT JOIN baseball_draft_picks pk ON pk.player_id = d.player_id AND pk.draft_id = ?
        WHERE COALESCE(d.tag, '') != ''
        ORDER BY COALESCE(d.queue_order, 999999) ASC, COALESCE(p.adp, 9999) ASC
        """,
        (draft["id"],),
    ).fetchall()

    players_out: List[Dict[str, Any]] = []
    counts_by_tag: Dict[str, int] = {"target": 0, "sleeper": 0, "avoid": 0}

    for tr in tagged_rows:
        pid = int(tr["player_id"])
        tag_val = str(tr["tag"] or "").lower().strip()
        if tag_val in counts_by_tag:
            counts_by_tag[tag_val] += 1
        elif tag_val:
            counts_by_tag[tag_val] = counts_by_tag.get(tag_val, 0) + 1

        base = val_map.get(pid)
        if base is None:
            sc = statcast_map.get(pid, {})
            base = {
                "player_id": pid,
                "mlbam_id": tr["mlbam_id"],
                "fangraphs_id": tr["fangraphs_id"],
                "name": tr["name"],
                "team": tr["team"],
                "positions": tr["positions"] or tr["primary_pos"],
                "primary_pos": tr["primary_pos"],
                "player_type": tr["player_type"],
                "age": tr["age"],
                "adp": tr["adp"],
                "adp_min": tr["adp_min"],
                "adp_max": tr["adp_max"],
                "overall_rank": 0,
                "pos_rank": 0,
                "dollars": 0.0,
                "total_z": 0.0,
                "var_z": 0.0,
                "adp_surplus": None,
                "rank_vs_adp": None,
                "stats": {},
                "z_by_cat": {},
                "m_by_cat": {},
                "statcast": _build_statcast_payload(sc),
                "draft_status": tr["pk_status"] or "available",
                "drafted_price": tr["pk_drafted_price"],
                "drafted_round": tr["pk_drafted_round"],
                "drafted_pick": tr["pk_drafted_pick"],
                "queue_order": tr["queue_order"],
                "roster_slot": tr["pk_roster_slot"] or "",
                "tag": tag_val,
                "notes": tr["notes"] or "",
                "exposure_count": exp_map[pid]["count"] if pid in exp_map else 0,
                "exposure_total_drafts": exp_total,
                "exposure_pct": exp_map[pid]["pct"] if pid in exp_map else 0.0,
                "owned_draft_names": list(exp_map[pid]["draft_names"]) if pid in exp_map else [],
            }

        adp = base.get("adp")
        est_round = math.ceil(float(adp) / max(1, num_teams)) if (adp is not None and float(adp) > 0) else None
        fall = round(float(current_pick) - float(adp), 1) if (adp is not None and float(adp) > 0) else None
        likely_gone = bool(
            base.get("draft_status") == "available"
            and adp is not None
            and float(adp) > 0
            and float(adp) < float(survival_pick)
        )

        players_out.append(
            {
                **base,
                "estimated_round": est_round,
                "fall_from_adp": fall,
                "likely_gone_before_next": likely_gone,
            }
        )

    players_out.sort(
        key=lambda p: (
            p.get("queue_order") if p.get("queue_order") is not None else 999999,
            p["overall_rank"] if p.get("overall_rank", 0) > 0 else 999999,
        )
    )

    return {
        "draft_id": draft["id"],
        "draft_name": draft["name"],
        "source": valuations["source"],
        "total_tagged": len(players_out),
        "counts_by_tag": counts_by_tag,
        "num_teams": num_teams,
        "draft_slot": draft_slot,
        "current_pick": current_pick,
        "next_my_pick": next_my_pick,
        "players": players_out,
    }


def compute_portfolio_exposure(
    conn: sqlite3.Connection,
    source: str = "consensus",
    include_archived: bool = False,
) -> Dict[str, Any]:
    all_drafts = list_drafts(conn)
    included = all_drafts if include_archived else [d for d in all_drafts if d["status"] != "archived"]

    base_valuations = compute_roto_valuations(conn, source=source)
    val_by_id = {p["player_id"]: p for p in base_valuations["players"]}
    tags_map = {
        int(r["player_id"]): str(r["tag"] or "")
        for r in conn.execute("SELECT player_id, tag FROM baseball_draft_state").fetchall()
    }
    players_tbl = {
        int(r["id"]): dict(r)
        for r in conn.execute("SELECT * FROM baseball_players").fetchall()
    }

    draft_cards: List[Dict[str, Any]] = []
    active_drafts = 0
    completed_drafts = 0
    total_picks_made = 0

    for d in included:
        if d["status"] == "active":
            active_drafts += 1
        elif d["status"] == "completed":
            completed_drafts += 1
        board = compute_draft_board(conn, source=source, draft_id=d["id"])
        total_picks_made += int(board["filled_spots"])
        draft_cards.append(
            {
                "draft_id": d["id"],
                "name": d["name"],
                "status": d["status"],
                "draft_slot": d["draft_slot"],
                "current_pick": d["current_pick"],
                "current_round": d["current_round"],
                "total_picks": d["total_picks"],
                "draft_rounds": d["draft_rounds"],
                "entry_fee": d.get("entry_fee"),
                "notes": d.get("notes") or "",
                "filled_spots": board["filled_spots"],
                "active_filled": board["active_filled"],
                "bench_filled": board["bench_filled"],
                "active_capacity": board["active_capacity"],
                "bench_capacity": board["bench_capacity"],
                "hitter_count": board["hitter_count"],
                "pitcher_count": board["pitcher_count"],
                "active_ip": board["active_ip"],
                "total_roster_ip": board["total_roster_ip"],
                "min_ip": board["min_ip"],
                "category_standings": board["category_standings"],
                "depth_checks": board["depth_checks"],
            }
        )

    exposures: List[Dict[str, Any]] = []
    total_drafts = len(included)
    if total_drafts > 0:
        _, exp_map = _load_exposure_map(conn, include_archived=include_archived)
        for pid, bucket in exp_map.items():
            entries = bucket["entries"]
            picks = bucket["picks"]
            avg_pick = round(sum(picks) / len(picks), 1) if picks else None
            min_pick = min(picks) if picks else None
            max_pick = max(picks) if picks else None

            vp = val_by_id.get(pid)
            tp = players_tbl.get(pid, {})
            adp = vp.get("adp") if vp else tp.get("adp")
            avg_vs_adp = (
                round(avg_pick - float(adp), 1)
                if (avg_pick is not None and adp is not None and float(adp) > 0)
                else None
            )
            exposures.append(
                {
                    "player_id": pid,
                    "name": (vp or tp).get("name") or f"Player #{pid}",
                    "team": (vp or tp).get("team") or "",
                    "positions": (vp or tp).get("positions") or (vp or tp).get("primary_pos") or "",
                    "primary_pos": (vp or tp).get("primary_pos") or "",
                    "player_type": (vp or tp).get("player_type") or "batter",
                    "adp": adp,
                    "dollars": float(vp["dollars"]) if vp else 0.0,
                    "overall_rank": int(vp["overall_rank"]) if vp else 0,
                    "tag": tags_map.get(pid, ""),
                    "owned_count": bucket["count"],
                    "total_drafts": total_drafts,
                    "exposure_pct": bucket["pct"],
                    "avg_pick": avg_pick,
                    "min_pick": min_pick,
                    "max_pick": max_pick,
                    "avg_pick_vs_adp": avg_vs_adp,
                    "draft_entries": entries,
                }
            )

        exposures.sort(
            key=lambda x: (
                -x["owned_count"],
                x["avg_pick"] if x["avg_pick"] is not None else 99999.0,
                x["overall_rank"] if x["overall_rank"] > 0 else 99999,
            )
        )

    return {
        "source": base_valuations["source"],
        "total_drafts": total_drafts,
        "active_drafts": active_drafts,
        "completed_drafts": completed_drafts,
        "unique_players_owned": len(exposures),
        "total_picks_made": total_picks_made,
        "drafts": draft_cards,
        "exposures": exposures,
    }
