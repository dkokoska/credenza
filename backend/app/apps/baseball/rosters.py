from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
from datetime import datetime, timezone
import io
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

import requests

from .mlb_sync import _HEADERS, normalize_player_name
from .schema import resolve_draft

DIVISION_ORDER = [
    "AL East",
    "AL Central",
    "AL West",
    "NL East",
    "NL Central",
    "NL West",
]

MLB_TEAMS_META: Dict[str, Dict[str, str]] = {
    # AL East
    "BAL": {"team_name": "Baltimore Orioles", "league": "AL", "division": "AL East"},
    "BOS": {"team_name": "Boston Red Sox", "league": "AL", "division": "AL East"},
    "NYY": {"team_name": "New York Yankees", "league": "AL", "division": "AL East"},
    "TB": {"team_name": "Tampa Bay Rays", "league": "AL", "division": "AL East"},
    "TOR": {"team_name": "Toronto Blue Jays", "league": "AL", "division": "AL East"},
    # AL Central
    "CWS": {"team_name": "Chicago White Sox", "league": "AL", "division": "AL Central"},
    "CLE": {"team_name": "Cleveland Guardians", "league": "AL", "division": "AL Central"},
    "DET": {"team_name": "Detroit Tigers", "league": "AL", "division": "AL Central"},
    "KC": {"team_name": "Kansas City Royals", "league": "AL", "division": "AL Central"},
    "MIN": {"team_name": "Minnesota Twins", "league": "AL", "division": "AL Central"},
    # AL West
    "ATH": {"team_name": "Athletics", "league": "AL", "division": "AL West"},
    "HOU": {"team_name": "Houston Astros", "league": "AL", "division": "AL West"},
    "LAA": {"team_name": "Los Angeles Angels", "league": "AL", "division": "AL West"},
    "SEA": {"team_name": "Seattle Mariners", "league": "AL", "division": "AL West"},
    "TEX": {"team_name": "Texas Rangers", "league": "AL", "division": "AL West"},
    # NL East
    "ATL": {"team_name": "Atlanta Braves", "league": "NL", "division": "NL East"},
    "MIA": {"team_name": "Miami Marlins", "league": "NL", "division": "NL East"},
    "NYM": {"team_name": "New York Mets", "league": "NL", "division": "NL East"},
    "PHI": {"team_name": "Philadelphia Phillies", "league": "NL", "division": "NL East"},
    "WSH": {"team_name": "Washington Nationals", "league": "NL", "division": "NL East"},
    # NL Central
    "CHC": {"team_name": "Chicago Cubs", "league": "NL", "division": "NL Central"},
    "CIN": {"team_name": "Cincinnati Reds", "league": "NL", "division": "NL Central"},
    "MIL": {"team_name": "Milwaukee Brewers", "league": "NL", "division": "NL Central"},
    "PIT": {"team_name": "Pittsburgh Pirates", "league": "NL", "division": "NL Central"},
    "STL": {"team_name": "St. Louis Cardinals", "league": "NL", "division": "NL Central"},
    # NL West
    "ARI": {"team_name": "Arizona Diamondbacks", "league": "NL", "division": "NL West"},
    "COL": {"team_name": "Colorado Rockies", "league": "NL", "division": "NL West"},
    "LAD": {"team_name": "Los Angeles Dodgers", "league": "NL", "division": "NL West"},
    "SD": {"team_name": "San Diego Padres", "league": "NL", "division": "NL West"},
    "SF": {"team_name": "San Francisco Giants", "league": "NL", "division": "NL West"},
}

TEAM_ABBR_ALIASES: Dict[str, str] = {
    "AZ": "ARI",
    "ARZ": "ARI",
    "CHW": "CWS",
    "CHA": "CWS",
    "KCR": "KC",
    "KCA": "KC",
    "SDP": "SD",
    "SDN": "SD",
    "SFG": "SF",
    "SFN": "SF",
    "TBR": "TB",
    "TBA": "TB",
    "TAM": "TB",
    "WSN": "WSH",
    "WAS": "WSH",
    "MON": "WSH",
    "OAK": "ATH",
    "A'S": "ATH",
    "AS": "ATH",
    "FLA": "MIA",
    "ANA": "LAA",
    "CAL": "LAA",
    "NYA": "NYY",
    "NYN": "NYM",
    "CHN": "CHC",
    "LAN": "LAD",
    "SLN": "STL",
}

_LINEUP_POS_PRIORITY = {
    "C": 1,
    "1B": 2,
    "2B": 3,
    "SS": 4,
    "3B": 5,
    "LF": 6,
    "CF": 7,
    "RF": 8,
    "OF": 9,
    "DH": 10,
    "UTIL": 11,
}


def canonical_team_abbr(raw: Optional[str]) -> str:
    s = str(raw or "").strip().upper()
    if not s:
        return ""
    return TEAM_ABBR_ALIASES.get(s, s)


# 3-year Statcast-style Baseball Savant Park Factors (100 = MLB Neutral)
MLB_PARK_FACTORS: Dict[str, Dict[str, Any]] = {
    "ARI": {"overall": 101, "hr": 91, "avg": 103, "runs": 102, "label": "Chase Field (Neutral / +AVG)"},
    "ATH": {"overall": 102, "hr": 104, "avg": 102, "runs": 103, "label": "Sutter Health Park (+Hitter)"},
    "ATL": {"overall": 101, "hr": 104, "avg": 101, "runs": 101, "label": "Truist Park (Neutral / +HR)"},
    "BAL": {"overall": 98, "hr": 99, "avg": 99, "runs": 98, "label": "Camden Yards (Neutral)"},
    "BOS": {"overall": 106, "hr": 101, "avg": 107, "runs": 107, "label": "Fenway Park (Hitter Friendly)"},
    "CHC": {"overall": 100, "hr": 102, "avg": 99, "runs": 101, "label": "Wrigley Field (Wind-Dependent)"},
    "CIN": {"overall": 105, "hr": 121, "avg": 101, "runs": 106, "label": "Great American Ball Park (+HR Bandbox)"},
    "CLE": {"overall": 97, "hr": 94, "avg": 98, "runs": 97, "label": "Progressive Field (Slight Pitcher)"},
    "COL": {"overall": 112, "hr": 115, "avg": 114, "runs": 118, "label": "Coors Field (Extreme Hitter)"},
    "CWS": {"overall": 101, "hr": 106, "avg": 100, "runs": 101, "label": "Rate Field (+HR)"},
    "DET": {"overall": 97, "hr": 92, "avg": 99, "runs": 97, "label": "Comerica Park (Pitcher Friendly)"},
    "HOU": {"overall": 100, "hr": 103, "avg": 100, "runs": 100, "label": "Daikin Park (Neutral)"},
    "KC": {"overall": 101, "hr": 89, "avg": 104, "runs": 101, "label": "Kauffman Stadium (+AVG / -HR)"},
    "LAA": {"overall": 102, "hr": 108, "avg": 100, "runs": 102, "label": "Angel Stadium (+HR)"},
    "LAD": {"overall": 100, "hr": 110, "avg": 98, "runs": 100, "label": "Dodger Stadium (+HR)"},
    "MIA": {"overall": 98, "hr": 91, "avg": 101, "runs": 97, "label": "loanDepot park (Pitcher Friendly)"},
    "MIL": {"overall": 99, "hr": 104, "avg": 98, "runs": 99, "label": "American Family Field (Neutral / +HR)"},
    "MIN": {"overall": 100, "hr": 100, "avg": 100, "runs": 100, "label": "Target Field (Neutral)"},
    "NYM": {"overall": 96, "hr": 96, "avg": 96, "runs": 96, "label": "Citi Field (Pitcher Friendly)"},
    "NYY": {"overall": 100, "hr": 112, "avg": 98, "runs": 101, "label": "Yankee Stadium (+LHB HR)"},
    "PHI": {"overall": 102, "hr": 111, "avg": 100, "runs": 103, "label": "Citizens Bank Park (+HR)"},
    "PIT": {"overall": 97, "hr": 88, "avg": 100, "runs": 97, "label": "PNC Park (Pitcher / -HR)"},
    "SD": {"overall": 96, "hr": 95, "avg": 97, "runs": 96, "label": "Petco Park (Pitcher Friendly)"},
    "SEA": {"overall": 92, "hr": 94, "avg": 92, "runs": 91, "label": "T-Mobile Park (Strong Pitcher)"},
    "SF": {"overall": 95, "hr": 84, "avg": 98, "runs": 95, "label": "Oracle Park (Pitcher / -HR)"},
    "STL": {"overall": 98, "hr": 93, "avg": 100, "runs": 98, "label": "Busch Stadium (Slight Pitcher)"},
    "TB": {"overall": 99, "hr": 99, "avg": 99, "runs": 99, "label": "Tropicana / Rays Park (Neutral)"},
    "TEX": {"overall": 100, "hr": 104, "avg": 99, "runs": 100, "label": "Globe Life Field (Neutral)"},
    "TOR": {"overall": 100, "hr": 102, "avg": 100, "runs": 101, "label": "Rogers Centre (Neutral)"},
    "WSH": {"overall": 100, "hr": 97, "avg": 101, "runs": 100, "label": "Nationals Park (Neutral)"},
}


def get_park_factor(team: Optional[str]) -> Optional[Dict[str, Any]]:
    abbr = canonical_team_abbr(team)
    raw = MLB_PARK_FACTORS.get(abbr)
    if not raw:
        return None
    overall = int(raw["overall"])
    hr = int(raw["hr"])
    tier = "hitter" if (overall >= 103 or hr >= 108) else ("pitcher" if overall <= 96 else "neutral")
    return {**raw, "tier": tier}


def normalize_roster_status(code: Optional[str], desc: Optional[str] = None) -> str:
    c = str(code or "").strip().upper()
    d = str(desc or "").strip().upper()
    combined = f"{c} {d}".strip()
    if not combined:
        return "ACT"
    if c in ("A", "ACT") or "ACTIVE" in d:
        return "ACT"
    if "60" in combined and ("IL" in combined or "INJURED" in combined or c.startswith("D")):
        return "IL-60"
    if "15" in combined and ("IL" in combined or "INJURED" in combined or c.startswith("D")):
        return "IL-15"
    if "10" in combined and ("IL" in combined or "INJURED" in combined or c.startswith("D")):
        return "IL-10"
    if "7" in combined and ("IL" in combined or "INJURED" in combined or c.startswith("D")):
        return "IL-7"
    if c in ("D60", "IL60", "IL-60"):
        return "IL-60"
    if c in ("D15", "IL15", "IL-15"):
        return "IL-15"
    if c in ("D10", "IL10", "IL-10"):
        return "IL-10"
    if c in ("D7", "IL7", "IL-7"):
        return "IL-7"
    if c in ("IL", "DL") or "INJURED LIST" in d or c.startswith("IL"):
        return "IL-10"
    if c in ("SUSP", "SU", "RI", "RESTRICTED") or "SUSP" in d or "RESTRICTED" in d:
        return "SUSP"
    if c in ("NRI",) or "NON-ROSTER" in d or "NON ROSTER" in d:
        return "NRI"
    if c in ("MIN", "OPT", "MI", "AAA", "AA") or "OPTION" in d or "MINOR" in d or "REASSIGN" in d:
        return "MIN"
    if c in ("RM", "40M", "40-MAN"):
        return "40M"
    if c in ("BRV", "PAT", "FAM"):
        return "ACT"
    return c[:8] if len(c) <= 8 else "ACT"


def is_il_status(status: Optional[str]) -> bool:
    s = str(status or "").strip().upper()
    return s.startswith("IL") or s in ("SUSP", "DL")


def _normalize_role_tag(raw: Optional[str]) -> str:
    s = str(raw or "").strip().upper()
    if not s:
        return ""
    if s in ("CLOSER", "CL"):
        return "CL"
    if "COMM" in s or "CO-CLOSER" in s or "COCLOSER" in s:
        return "COMM"
    if s in ("SU", "SU1", "SETUP", "SET-UP", "SETUP1"):
        return "SU1"
    if s in ("SU2", "SETUP2"):
        return "SU2"
    if s in ("MR", "RP", "LR", "MIDDLE"):
        return "MR"
    if re.fullmatch(r"SP[1-6]", s):
        return s
    if s in ("SP", "STARTER", "ROTATION"):
        return "SP"
    if "PLAT" in s or s in ("SH", "TIME", "TIMESHARE"):
        return "PLAT"
    if s in ("BN", "BENCH"):
        return "BN"
    if s in ("START", "REG", "REGULAR", "EVERYDAY"):
        return "START"
    m_bo = re.fullmatch(r"#?([1-9])", s)
    if m_bo:
        return f"#{m_bo.group(1)}"
    return s[:12]


def _normalize_pos_and_type(raw_pos: str, role_hint: str = "") -> Tuple[str, str, str]:
    pos_clean = str(raw_pos or "").strip().upper()
    role_u = str(role_hint or "").strip().upper()
    tokens = [t.strip().upper() for t in re.split(r"[/,\s]+", pos_clean) if t.strip()]
    is_pitcher = any(t in ("P", "SP", "RP", "CL", "SU", "MR", "LHP", "RHP") for t in tokens)
    if not is_pitcher and role_u:
        if role_u.startswith("SP") or role_u in ("CL", "COMM", "SU1", "SU2", "MR", "RP"):
            is_pitcher = True

    if is_pitcher:
        if any(t in ("SP",) for t in tokens) or role_u.startswith("SP"):
            p = "SP"
        elif any(t in ("RP", "CL", "SU", "MR") for t in tokens) or role_u in ("CL", "COMM", "SU1", "SU2", "MR"):
            p = "RP"
        else:
            p = "P"
        return p, p, "pitcher"

    mapped: List[str] = []
    for t in tokens:
        if t in ("LF", "CF", "RF"):
            t = "OF"
        elif t == "UT":
            t = "UTIL"
        if t in ("C", "1B", "2B", "3B", "SS", "OF", "DH", "UTIL", "MI", "CI") and t not in mapped:
            mapped.append(t)
    if not mapped:
        mapped = ["UTIL"]
    return "/".join(mapped), mapped[0], "batter"


def _fetch_mlb_teams_full(timeout: int = 15) -> List[Dict[str, Any]]:
    resp = requests.get(
        "https://statsapi.mlb.com/api/v1/teams?sportId=1",
        headers=_HEADERS,
        timeout=timeout,
    )
    resp.raise_for_status()
    teams: List[Dict[str, Any]] = []
    for t in resp.json().get("teams") or []:
        tid = t.get("id")
        raw_abbr = t.get("abbreviation") or t.get("teamCode") or ""
        abbr = canonical_team_abbr(raw_abbr)
        if tid and abbr in MLB_TEAMS_META:
            teams.append({"id": int(tid), "abbr": abbr, "name": t.get("name") or MLB_TEAMS_META[abbr]["team_name"]})
    return teams


def _fetch_team_roster(team_id: int, roster_type: str, timeout: int = 15) -> List[Dict[str, Any]]:
    resp = requests.get(
        f"https://statsapi.mlb.com/api/v1/teams/{team_id}/roster?rosterType={roster_type}",
        headers=_HEADERS,
        timeout=timeout,
    )
    if resp.status_code != 200:
        return []
    return resp.json().get("roster") or []


def _find_player_row(
    conn: sqlite3.Connection,
    *,
    mlbam_id: Optional[int] = None,
    fg_id: Optional[str] = None,
    name_norm: str = "",
    player_type: str = "",
) -> Optional[sqlite3.Row]:
    if mlbam_id:
        row = conn.execute("SELECT * FROM baseball_players WHERE mlbam_id = ?", (mlbam_id,)).fetchone()
        if row:
            return row
    if fg_id:
        row = conn.execute("SELECT * FROM baseball_players WHERE fangraphs_id = ?", (fg_id,)).fetchone()
        if row:
            return row
    if name_norm and player_type:
        row = conn.execute(
            "SELECT * FROM baseball_players WHERE name_norm = ? AND player_type = ?",
            (name_norm, player_type),
        ).fetchone()
        if row:
            return row
    if name_norm:
        row = conn.execute("SELECT * FROM baseball_players WHERE name_norm = ?", (name_norm,)).fetchone()
        if row:
            return row
    return None


def sync_mlb_rosters(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Fetch 40-man + official depth chart rosters across all 30 MLB clubs."""
    warnings: List[str] = []
    teams = _fetch_mlb_teams_full()
    if not teams:
        raise ValueError("Unable to retrieve MLB teams from statsapi.mlb.com.")

    team_rosters: Dict[str, Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]] = {}

    def _pull_one(team_info: Dict[str, Any]) -> Tuple[str, List[Dict[str, Any]], List[Dict[str, Any]]]:
        tid = team_info["id"]
        abbr = team_info["abbr"]
        r40 = _fetch_team_roster(tid, "40Man")
        r_dc = _fetch_team_roster(tid, "depthChart")
        return abbr, r40, r_dc

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(_pull_one, t) for t in teams]
        for fut in as_completed(futures):
            try:
                abbr, r40, r_dc = fut.result()
                team_rosters[abbr] = (r40, r_dc)
            except Exception as exc:
                warnings.append(f"Team roster fetch warning: {exc}")

    now_iso = datetime.now(timezone.utc).isoformat()
    matched = 0
    created = 0
    il_count = 0

    for abbr, (r40, r_dc) in team_rosters.items():
        by_mlbam: Dict[int, Dict[str, Any]] = {}
        pos_counters: Dict[str, int] = {}

        # 1. Process 40-Man entries (authoritative for 40-man membership & IL/Active status)
        for entry in r40:
            person = entry.get("person") or {}
            pid = person.get("id")
            if not pid:
                continue
            mid = int(pid)
            pos_raw = ((entry.get("position") or {}).get("abbreviation") or "").upper()
            st_obj = entry.get("status") or {}
            st_code = st_obj.get("code") or ""
            st_desc = st_obj.get("description") or ""
            norm_status = normalize_roster_status(st_code, st_desc)
            by_mlbam[mid] = {
                "mlbam_id": mid,
                "name": str(person.get("fullName") or "").strip(),
                "team": abbr,
                "raw_pos": pos_raw,
                "roster_status": norm_status,
                "roster_status_desc": str(st_desc or norm_status),
                "on_40_man": 0 if norm_status == "NRI" else 1,
                "depth_pos": "",
                "depth_order": None,
            }

        # 2. Overlay MLB official depth chart order (and catch NRIs / non-40 depth)
        for entry in r_dc:
            person = entry.get("person") or {}
            pid = person.get("id")
            if not pid:
                continue
            mid = int(pid)
            pos_raw = ((entry.get("position") or {}).get("abbreviation") or "").upper()
            depth_pos_key = pos_raw or "UTIL"
            pos_counters[depth_pos_key] = pos_counters.get(depth_pos_key, 0) + 1
            d_order = pos_counters[depth_pos_key]

            st_obj = entry.get("status") or {}
            st_code = st_obj.get("code") or ""
            st_desc = st_obj.get("description") or ""
            norm_status = normalize_roster_status(st_code, st_desc)

            if mid in by_mlbam:
                rec = by_mlbam[mid]
                if not rec["depth_pos"]:
                    rec["depth_pos"] = depth_pos_key
                    rec["depth_order"] = d_order
                if rec["roster_status"] in ("", "ACT", "40M") and norm_status not in ("", "ACT"):
                    rec["roster_status"] = norm_status
                    rec["roster_status_desc"] = str(st_desc or norm_status)
                if not rec["raw_pos"] and pos_raw:
                    rec["raw_pos"] = pos_raw
            else:
                by_mlbam[mid] = {
                    "mlbam_id": mid,
                    "name": str(person.get("fullName") or "").strip(),
                    "team": abbr,
                    "raw_pos": pos_raw,
                    "roster_status": norm_status,
                    "roster_status_desc": str(st_desc or norm_status),
                    "on_40_man": 0,
                    "depth_pos": depth_pos_key,
                    "depth_order": d_order,
                }

        for mid, rec in by_mlbam.items():
            if not rec["name"]:
                continue
            name_norm = normalize_player_name(rec["name"])
            pos_str, primary_pos, ptype = _normalize_pos_and_type(rec["raw_pos"] or rec["depth_pos"])
            if is_il_status(rec["roster_status"]):
                il_count += 1

            existing = _find_player_row(
                conn,
                mlbam_id=mid,
                name_norm=name_norm,
                player_type=ptype,
            )
            if existing is not None:
                matched += 1
                prev_src = str(existing["roster_source"] or "")
                next_src = (
                    "mlb_api+rosterresource"
                    if "rosterresource" in prev_src.lower()
                    else "mlb_api"
                )
                # Preserve existing non-empty positions/primary_pos if they are richer (e.g. FanGraphs multi-pos)
                old_pos = str(existing["positions"] or "")
                old_prim = str(existing["primary_pos"] or "")
                conn.execute(
                    """
                    UPDATE baseball_players
                    SET mlbam_id = COALESCE(mlbam_id, ?),
                        team = ?,
                        positions = CASE WHEN ? != '' AND ? != 'P' THEN ? ELSE ? END,
                        primary_pos = CASE WHEN ? != '' AND ? != 'P' THEN ? ELSE ? END,
                        roster_status = ?,
                        roster_status_desc = ?,
                        on_40_man = ?,
                        depth_pos = CASE WHEN ? != '' THEN ? ELSE depth_pos END,
                        depth_order = COALESCE(?, depth_order),
                        roster_source = ?,
                        roster_updated_at = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        mid,
                        rec["team"],
                        old_pos,
                        old_pos,
                        old_pos,
                        pos_str,
                        old_prim,
                        old_prim,
                        old_prim,
                        primary_pos,
                        rec["roster_status"],
                        rec["roster_status_desc"],
                        rec["on_40_man"],
                        rec["depth_pos"],
                        rec["depth_pos"],
                        rec["depth_order"],
                        next_src,
                        now_iso,
                        now_iso,
                        int(existing["id"]),
                    ),
                )
            else:
                created += 1
                conn.execute(
                    """
                    INSERT INTO baseball_players (
                        mlbam_id, name, name_norm, team, positions, primary_pos, player_type,
                        roster_status, roster_status_desc, on_40_man, depth_pos, depth_order,
                        roster_source, roster_updated_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'mlb_api', ?, ?)
                    """,
                    (
                        mid,
                        rec["name"],
                        name_norm,
                        rec["team"],
                        pos_str,
                        primary_pos,
                        ptype,
                        rec["roster_status"],
                        rec["roster_status_desc"],
                        rec["on_40_man"],
                        rec["depth_pos"],
                        rec["depth_order"],
                        now_iso,
                        now_iso,
                    ),
                )

    conn.execute(
        """
        INSERT INTO baseball_imports (source_type, system_name, season, player_type, row_count, status, notes, created_at)
        VALUES ('mlb_roster_sync', 'MLB Rosters & Depth Charts', ?, 'all', ?, ?, ?, ?)
        """,
        (
            datetime.now(timezone.utc).year,
            matched + created,
            "partial" if warnings else "ok",
            f"Teams={len(team_rosters)}, Matched={matched}, Created={created}, IL={il_count}",
            now_iso,
        ),
    )
    conn.commit()
    return {
        "teams_synced": len(team_rosters),
        "players_matched": matched,
        "players_created": created,
        "il_count": il_count,
        "synced_at": now_iso,
        "warnings": warnings,
    }


def _get_col(row: Dict[str, str], *aliases: str) -> Optional[str]:
    for a in aliases:
        v = row.get(a.lower())
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    return None


def _canonical_name(raw_name: str) -> str:
    s = str(raw_name or "").strip()
    if "," in s and s.count(",") == 1:
        last, first = [x.strip() for x in s.split(",", 1)]
        if first and last:
            return f"{first} {last}"
    return s


def _parse_roster_resource_lines(raw_text: str, team_override: Optional[str]) -> List[Dict[str, Any]]:
    """Fallback parser for pasted RosterResource team text lines (e.g. `1. Shohei Ohtani (L) DH`)."""
    fallback_team = canonical_team_abbr(team_override)
    if not fallback_team:
        raise ValueError(
            "Pasted text has no CSV header with a 'Team' column. Please select a Team or paste a CSV/TSV table with Name & Team columns."
        )

    parsed: List[Dict[str, Any]] = []
    current_section = ""
    lineup_re = re.compile(r"^#?([1-9])[.):\-\s]+(.+)$")
    role_prefix_re = re.compile(
        r"^(SP[1-6]|CL|COMM|SU[12]?|MR|IL-?(?:7|10|15|60)|IL|SUSP|MIN|NRI|BN|PLAT|C|1B|2B|3B|SS|LF|CF|RF|OF|DH)\s*[:\-\s]\s*(.+)$",
        re.IGNORECASE,
    )

    for raw_line in raw_text.splitlines():
        ln = raw_line.strip()
        if not ln:
            continue
        upper_ln = ln.upper()
        if upper_ln in ("LINEUP", "PROJECTED LINEUP", "STARTING LINEUP", "BATTERS"):
            current_section = "LINEUP"
            continue
        if upper_ln in ("BENCH", "RESERVES"):
            current_section = "BENCH"
            continue
        if upper_ln in ("ROTATION", "STARTING ROTATION", "STARTING PITCHERS"):
            current_section = "ROTATION"
            continue
        if upper_ln in ("BULLPEN", "RELIEVERS", "CLOSER DEPTH CHART"):
            current_section = "BULLPEN"
            continue
        if "INJURED" in upper_ln or upper_ln in ("IL", "DISABLED LIST"):
            current_section = "IL"
            continue

        lineup_slot: Optional[int] = None
        role_tag = ""
        status = "ACT"
        depth_pos = ""
        rest = ln

        m_bo = lineup_re.match(ln)
        m_role = role_prefix_re.match(ln)
        if m_bo:
            lineup_slot = int(m_bo.group(1))
            rest = m_bo.group(2).strip()
        elif m_role:
            prefix = m_role.group(1).upper()
            rest = m_role.group(2).strip()
            if prefix.startswith("IL") or prefix == "SUSP":
                status = normalize_roster_status(prefix)
            elif prefix in ("MIN", "NRI"):
                status = prefix
            elif prefix in ("C", "1B", "2B", "3B", "SS", "LF", "CF", "RF", "OF", "DH"):
                depth_pos = prefix
            else:
                role_tag = _normalize_role_tag(prefix)

        if current_section == "IL" and status == "ACT":
            status = "IL-10"
        elif current_section == "BENCH" and not role_tag:
            role_tag = "BN"

        # Extract optional trailing/inline position token and batting/throwing hand note `(L)` / `(vs RHP)`
        platoon_note = ""
        m_parens = re.findall(r"\(([^)]+)\)", rest)
        for paren in m_parens:
            p_u = paren.strip().upper()
            if p_u in ("L", "R", "S", "B"):
                continue
            platoon_note = f"{platoon_note}; {paren.strip()}".strip("; ")
        rest_clean = re.sub(r"\([^)]*\)", " ", rest).strip()

        tokens = [t.strip(",") for t in rest_clean.split() if t.strip(",")]
        if not tokens:
            continue
        if not depth_pos and tokens[-1].upper() in ("C", "1B", "2B", "3B", "SS", "LF", "CF", "RF", "OF", "DH", "SP", "RP", "P"):
            depth_pos = tokens.pop().upper()
        name = _canonical_name(" ".join(tokens))
        if not name or len(name) < 2:
            continue

        if current_section == "ROTATION" and not depth_pos:
            depth_pos = "SP"
        elif current_section == "BULLPEN" and not depth_pos:
            depth_pos = "RP"

        parsed.append(
            {
                "name": name,
                "team": fallback_team,
                "depth_pos": depth_pos,
                "lineup_slot": lineup_slot,
                "role_tag": role_tag,
                "roster_status": status,
                "roster_status_desc": status,
                "on_40_man": 0 if status == "NRI" else 1,
                "depth_order": 1 if lineup_slot else None,
                "platoon_note": platoon_note,
                "fg_id": None,
                "mlbam_id": None,
            }
        )

    return parsed


def import_roster_resource(
    conn: sqlite3.Connection,
    *,
    raw_text: str,
    filename: str = "rosterresource.csv",
    team_override: Optional[str] = None,
) -> Dict[str, Any]:
    """Import FanGraphs RosterResource CSV/TSV or pasted depth-chart text."""
    text = str(raw_text or "").strip()
    if not text:
        raise ValueError("RosterResource upload or pasted text is empty.")

    lines = [ln for ln in text.splitlines() if ln.strip()]
    first = lines[0]
    has_tab_or_comma = "\t" in first or "," in first
    delimiter = "\t" if "\t" in first and ("," not in first or first.count("\t") >= first.count(",")) else ","

    structured_rows: List[Dict[str, Any]] = []
    used_line_parser = False

    if has_tab_or_comma:
        reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
        fields_lower = {str(h or "").strip().lower() for h in (reader.fieldnames or [])}
        if fields_lower & {"name", "player", "playername", "player name"}:
            default_team = canonical_team_abbr(team_override)
            for raw in reader:
                row = {str(k or "").strip().lower(): str(v or "").strip() for k, v in raw.items() if k is not None}
                raw_name = _get_col(row, "name", "player", "playername", "player name")
                if not raw_name:
                    continue
                name = _canonical_name(raw_name)
                team_raw = _get_col(row, "team", "tm", "mlb", "org") or default_team
                team = canonical_team_abbr(team_raw)
                depth_pos = (_get_col(row, "pos", "position", "depth pos", "slot", "elig") or "").upper()
                bo_raw = _get_col(row, "bo", "lineup", "order", "bat order", "batting order", "lineup slot", "spot")
                lineup_slot: Optional[int] = None
                if bo_raw:
                    m_bo = re.search(r"\d+", bo_raw)
                    if m_bo:
                        val = int(m_bo.group(0))
                        if 1 <= val <= 9:
                            lineup_slot = val
                role_raw = _get_col(row, "role", "pitching role", "bp role", "depth role", "tier", "closer role")
                role_tag = _normalize_role_tag(role_raw)
                status_raw = _get_col(row, "status", "il", "injury", "roster status", "injury status")
                roster_status = normalize_roster_status(status_raw, status_raw) if status_raw else "ACT"
                on_40_raw = _get_col(row, "40-man", "40man", "on_40_man", "40 man")
                on_40: Optional[int] = None
                if on_40_raw is not None:
                    on_40 = 1 if on_40_raw.upper() in ("Y", "YES", "1", "TRUE", "X") else 0
                elif roster_status == "NRI":
                    on_40 = 0
                depth_order_raw = _get_col(row, "depth", "depth order", "rank")
                depth_order: Optional[int] = None
                if depth_order_raw and depth_order_raw.isdigit():
                    depth_order = int(depth_order_raw)

                note_parts = [
                    x
                    for x in [
                        _get_col(row, "platoon", "splits"),
                        _get_col(row, "note", "notes", "injury note", "comments"),
                        _get_col(row, "return", "est. return", "timeline"),
                    ]
                    if x
                ]
                platoon_note = " | ".join(note_parts)
                fg_id = _get_col(row, "playerid", "fangraphs_id", "fg_id")
                mlbam_str = _get_col(row, "mlbamid", "mlbam_id", "player_id")
                mlbam_id = int(float(mlbam_str)) if mlbam_str and re.fullmatch(r"\d+(?:\.0+)?", mlbam_str) else None

                structured_rows.append(
                    {
                        "name": name,
                        "team": team,
                        "depth_pos": depth_pos,
                        "lineup_slot": lineup_slot,
                        "role_tag": role_tag,
                        "roster_status": roster_status,
                        "roster_status_desc": status_raw or roster_status,
                        "on_40_man": on_40,
                        "depth_order": depth_order,
                        "platoon_note": platoon_note,
                        "fg_id": fg_id,
                        "mlbam_id": mlbam_id,
                    }
                )

    if not structured_rows:
        used_line_parser = True
        structured_rows = _parse_roster_resource_lines(text, team_override)

    if not structured_rows:
        raise ValueError("Could not parse any player rows from the RosterResource input.")

    now_iso = datetime.now(timezone.utc).isoformat()
    matched = 0
    created = 0
    teams_touched: set[str] = set()
    warnings: List[str] = []

    if used_line_parser:
        warnings.append("Parsed raw RosterResource text lines using selected team.")

    for item in structured_rows:
        name = item["name"]
        name_norm = normalize_player_name(name)
        pos_str, primary_pos, ptype = _normalize_pos_and_type(item["depth_pos"], item["role_tag"])
        team = item["team"] or canonical_team_abbr(team_override)
        if team:
            teams_touched.add(team)

        existing = _find_player_row(
            conn,
            mlbam_id=item["mlbam_id"],
            fg_id=item["fg_id"],
            name_norm=name_norm,
            player_type=ptype if item["depth_pos"] or item["role_tag"] else "",
        )
        if existing is not None:
            matched += 1
            prev_src = str(existing["roster_source"] or "")
            next_src = "mlb_api+rosterresource" if "mlb_api" in prev_src.lower() else "rosterresource"
            conn.execute(
                """
                UPDATE baseball_players
                SET mlbam_id = COALESCE(mlbam_id, ?),
                    fangraphs_id = COALESCE(fangraphs_id, ?),
                    team = CASE WHEN ? != '' THEN ? ELSE team END,
                    roster_status = CASE WHEN ? != '' THEN ? ELSE roster_status END,
                    roster_status_desc = CASE WHEN ? != '' THEN ? ELSE roster_status_desc END,
                    on_40_man = COALESCE(?, on_40_man),
                    depth_pos = CASE WHEN ? != '' THEN ? ELSE depth_pos END,
                    depth_order = COALESCE(?, depth_order),
                    lineup_slot = COALESCE(?, lineup_slot),
                    role_tag = CASE WHEN ? != '' THEN ? ELSE role_tag END,
                    platoon_note = CASE WHEN ? != '' THEN ? ELSE platoon_note END,
                    roster_source = ?,
                    roster_updated_at = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    item["mlbam_id"],
                    item["fg_id"],
                    team,
                    team,
                    item["roster_status"],
                    item["roster_status"],
                    item["roster_status_desc"],
                    item["roster_status_desc"],
                    item["on_40_man"],
                    item["depth_pos"],
                    item["depth_pos"],
                    item["depth_order"],
                    item["lineup_slot"],
                    item["role_tag"],
                    item["role_tag"],
                    item["platoon_note"],
                    item["platoon_note"],
                    next_src,
                    now_iso,
                    now_iso,
                    int(existing["id"]),
                ),
            )
        else:
            created += 1
            conn.execute(
                """
                INSERT INTO baseball_players (
                    mlbam_id, fangraphs_id, name, name_norm, team, positions, primary_pos, player_type,
                    roster_status, roster_status_desc, on_40_man, depth_pos, depth_order,
                    lineup_slot, role_tag, platoon_note, roster_source, roster_updated_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'rosterresource', ?, ?)
                """,
                (
                    item["mlbam_id"],
                    item["fg_id"],
                    name,
                    name_norm,
                    team,
                    pos_str,
                    primary_pos,
                    ptype,
                    item["roster_status"],
                    item["roster_status_desc"],
                    item["on_40_man"],
                    item["depth_pos"] or primary_pos,
                    item["depth_order"],
                    item["lineup_slot"],
                    item["role_tag"],
                    item["platoon_note"],
                    now_iso,
                    now_iso,
                ),
            )

    conn.execute(
        """
        INSERT INTO baseball_imports (source_type, system_name, season, player_type, row_count, status, notes, created_at)
        VALUES ('roster_resource', 'FanGraphs RosterResource', ?, 'all', ?, 'ok', ?, ?)
        """,
        (
            datetime.now(timezone.utc).year,
            len(structured_rows),
            f"File={filename}, Teams={len(teams_touched)}, Matched={matched}, Created={created}",
            now_iso,
        ),
    )
    conn.commit()
    return {
        "imported_rows": len(structured_rows),
        "matched_existing": matched,
        "created_players": created,
        "teams_touched": sorted(teams_touched),
        "warnings": warnings,
    }


def _player_stat(p: Dict[str, Any], key: str) -> float:
    st = p.get("stats") or {}
    val = st.get(key)
    try:
        return float(val) if val is not None else 0.0
    except (TypeError, ValueError):
        return 0.0


def _is_sp_profile(p: Dict[str, Any]) -> bool:
    if p.get("player_type") != "pitcher":
        return False
    role_u = str(p.get("role_tag") or "").upper()
    if role_u.startswith("SP"):
        return True
    if role_u in ("CL", "COMM", "SU1", "SU2", "MR"):
        return False
    gs = _player_stat(p, "gs")
    ip = _player_stat(p, "ip")
    sv = _player_stat(p, "sv")
    dpos = str(p.get("depth_pos") or "").upper()
    ppos = str(p.get("primary_pos") or "").upper()
    if gs >= 5:
        return True
    if sv >= 3:
        return False
    if "SP" in dpos or ppos == "SP":
        return ip >= 35 or gs >= 3 or (ip == 0 and sv == 0)
    return ip >= 100 and sv < 3


def derive_roles_for_players(players_list: List[Dict[str, Any]]) -> Dict[int, str]:
    """Derive SP1-SP5, CL/COMM/SU/MR, #1-#9/START/PLAT/BN roles per MLB team."""
    derived: Dict[int, str] = {}
    by_team: Dict[str, List[Dict[str, Any]]] = {}

    for p in players_list:
        pid = int(p["player_id"])
        explicit = _normalize_role_tag(p.get("role_tag"))
        if explicit:
            derived[pid] = explicit
            continue
        team = canonical_team_abbr(p.get("team"))
        if not team:
            if p.get("lineup_slot") in range(1, 10):
                derived[pid] = f"#{int(p['lineup_slot'])}"
            continue
        by_team.setdefault(team, []).append(p)

    for _team, group in by_team.items():
        # Batters
        for p in group:
            if p.get("player_type") != "batter":
                continue
            pid = int(p["player_id"])
            if pid in derived:
                continue
            status = str(p.get("roster_status") or "").upper()
            l_slot = p.get("lineup_slot")
            if l_slot and 1 <= int(l_slot) <= 9:
                derived[pid] = f"#{int(l_slot)}"
                continue
            if is_il_status(status) or status in ("MIN", "NRI"):
                derived[pid] = ""
                continue
            pa = _player_stat(p, "pa")
            if pa <= 0:
                d_ord = p.get("depth_order")
                if d_ord == 1:
                    derived[pid] = "START"
                elif d_ord == 2:
                    derived[pid] = "BN"
                continue
            is_catcher = "C" in [x.strip().upper() for x in str(p.get("positions") or p.get("primary_pos") or "").split("/")]
            start_pa = 380 if is_catcher else 480
            plat_pa = 180 if is_catcher else 240
            if pa >= start_pa:
                derived[pid] = "START"
            elif pa >= plat_pa:
                derived[pid] = "PLAT"
            else:
                derived[pid] = "BN"

        # Healthy Starters (SP1-SP5) & Relievers (CL/COMM/SU1/SU2/MR)
        healthy_sps: List[Dict[str, Any]] = []
        healthy_rps: List[Dict[str, Any]] = []
        for p in group:
            if p.get("player_type") != "pitcher":
                continue
            pid = int(p["player_id"])
            if pid in derived:
                continue
            status = str(p.get("roster_status") or "").upper()
            if is_il_status(status) or status in ("MIN", "NRI"):
                derived[pid] = ""
                continue
            if _is_sp_profile(p):
                healthy_sps.append(p)
            else:
                healthy_rps.append(p)

        healthy_sps.sort(
            key=lambda x: (
                _player_stat(x, "gs") * 5.0 + _player_stat(x, "ip"),
                float(x.get("total_z") or -99),
            ),
            reverse=True,
        )
        for idx, sp in enumerate(healthy_sps, start=1):
            derived[int(sp["player_id"])] = f"SP{idx}" if idx <= 5 else "SP-D"

        healthy_rps.sort(
            key=lambda x: (
                _player_stat(x, "sv") * 3.0 + _player_stat(x, "hld") * 1.1 + _player_stat(x, "ip") * 0.05,
                float(x.get("total_z") or -99),
            ),
            reverse=True,
        )
        if healthy_rps:
            top_sv = _player_stat(healthy_rps[0], "sv")
            second_sv = _player_stat(healthy_rps[1], "sv") if len(healthy_rps) > 1 else 0.0
            locked_closer = top_sv >= 18.0 and second_sv < 10.0

            su_slot = 1
            for idx, rp in enumerate(healthy_rps):
                pid = int(rp["player_id"])
                sv = _player_stat(rp, "sv")
                if locked_closer:
                    if idx == 0:
                        derived[pid] = "CL"
                    elif su_slot <= 2:
                        derived[pid] = f"SU{su_slot}"
                        su_slot += 1
                    else:
                        derived[pid] = "MR"
                else:
                    if (top_sv >= 6.0 and (sv >= 6.0 or (idx < 2 and sv >= 4.0))) or (idx == 0 and sv >= 2.0):
                        derived[pid] = "COMM"
                    elif su_slot <= 2:
                        derived[pid] = f"SU{su_slot}"
                        su_slot += 1
                    else:
                        derived[pid] = "MR"

    return derived


def _to_depth_player_dict(p: Dict[str, Any]) -> Dict[str, Any]:
    stats = p.get("stats") or {}
    return {
        "player_id": int(p["player_id"]),
        "mlbam_id": p.get("mlbam_id"),
        "name": p["name"],
        "team": canonical_team_abbr(p.get("team")),
        "positions": p.get("positions") or p.get("primary_pos") or "",
        "primary_pos": p.get("primary_pos") or "",
        "player_type": p.get("player_type") or "batter",
        "age": p.get("age"),
        "adp": p.get("adp"),
        "overall_rank": int(p.get("overall_rank") or 0),
        "dollars": float(p.get("dollars") or 0.0),
        "total_z": float(p.get("total_z") or 0.0),
        "roster_status": str(p.get("roster_status") or ""),
        "roster_status_desc": str(p.get("roster_status_desc") or ""),
        "on_40_man": p.get("on_40_man"),
        "depth_pos": str(p.get("depth_pos") or ""),
        "depth_order": p.get("depth_order"),
        "lineup_slot": p.get("lineup_slot"),
        "derived_role": str(p.get("derived_role") or ""),
        "platoon_note": str(p.get("platoon_note") or ""),
        "roster_source": str(p.get("roster_source") or ""),
        "draft_status": str(p.get("draft_status") or "available"),
        "tag": str(p.get("tag") or ""),
        "exposure_count": int(p.get("exposure_count") or 0),
        "exposure_total_drafts": int(p.get("exposure_total_drafts") or 0),
        "exposure_pct": float(p.get("exposure_pct") or 0.0),
        "owned_draft_names": list(p.get("owned_draft_names") or []),
        "breakout_score": p.get("breakout_score"),
        "breakout_signal": str(p.get("breakout_signal") or ""),
        "proj_pa": float(stats.get("pa")) if stats.get("pa") is not None else None,
        "proj_hr": float(stats.get("hr")) if stats.get("hr") is not None else None,
        "proj_sb": float(stats.get("sb")) if stats.get("sb") is not None else None,
        "proj_avg": float(stats.get("avg")) if stats.get("avg") is not None else None,
        "proj_gs": float(stats.get("gs")) if stats.get("gs") is not None else None,
        "proj_ip": float(stats.get("ip")) if stats.get("ip") is not None else None,
        "proj_sv": float(stats.get("sv")) if stats.get("sv") is not None else None,
        "proj_hld": float(stats.get("hld")) if stats.get("hld") is not None else None,
        "proj_era": float(stats.get("era")) if stats.get("era") is not None else None,
    }


def _pick_team_lineup_and_bench(healthy_bats: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    explicit_lineup = [b for b in healthy_bats if b.get("lineup_slot") and 1 <= int(b["lineup_slot"]) <= 9]
    if explicit_lineup:
        explicit_ids = {int(b["player_id"]) for b in explicit_lineup}
        lineup = sorted(explicit_lineup, key=lambda x: (int(x["lineup_slot"]), -(_player_stat(x, "pa"))))
        # Fill up to 9 if partial lineup imported
        if len(lineup) < 9:
            remaining = sorted(
                [b for b in healthy_bats if int(b["player_id"]) not in explicit_ids],
                key=lambda x: (_player_stat(x, "pa"), float(x.get("total_z") or -99)),
                reverse=True,
            )
            for b in remaining:
                if len(lineup) >= 9:
                    break
                lineup.append(b)
                explicit_ids.add(int(b["player_id"]))
        bench = sorted(
            [b for b in healthy_bats if int(b["player_id"]) not in explicit_ids],
            key=lambda x: (_player_stat(x, "pa"), float(x.get("total_z") or -99)),
            reverse=True,
        )
        return lineup, bench

    # Heuristic 9-man lineup: best projected PA at each core position, then top remaining for DH/OF
    chosen_ids: set[int] = set()
    lineup: List[Dict[str, Any]] = []

    def _eligible(b: Dict[str, Any], target_pos: str) -> bool:
        dpos = str(b.get("depth_pos") or "").upper()
        toks = [x.strip().upper() for x in str(b.get("positions") or b.get("primary_pos") or "").split("/") if x.strip()]
        if target_pos == "OF":
            return dpos in ("LF", "CF", "RF", "OF") or "OF" in toks
        return dpos == target_pos or target_pos in toks

    ranked_bats = sorted(
        healthy_bats,
        key=lambda x: (
            1 if str(x.get("derived_role") or "") == "START" else 0,
            _player_stat(x, "pa"),
            float(x.get("total_z") or -99),
        ),
        reverse=True,
    )

    for slot in ("C", "1B", "2B", "3B", "SS", "OF", "OF", "OF"):
        for b in ranked_bats:
            pid = int(b["player_id"])
            if pid not in chosen_ids and _eligible(b, slot):
                chosen_ids.add(pid)
                lineup.append(b)
                break

    for b in ranked_bats:
        if len(lineup) >= 9:
            break
        pid = int(b["player_id"])
        if pid not in chosen_ids:
            chosen_ids.add(pid)
            lineup.append(b)

    bench = [b for b in ranked_bats if int(b["player_id"]) not in chosen_ids]
    return lineup, bench


def compute_depth_charts(
    conn: sqlite3.Connection,
    *,
    source: str = "consensus",
    draft_id: Optional[int] = None,
    team_filter: Optional[str] = None,
) -> Dict[str, Any]:
    from .valuation import _load_exposure_map, compute_roto_valuations

    draft = resolve_draft(conn, draft_id)
    val = compute_roto_valuations(conn, source=source, draft_id=draft["id"])
    projected_players = list(val["players"])
    seen_pids = {int(p["player_id"]) for p in projected_players}

    # Include unprojected players that have synced roster / RosterResource info (e.g., IL-60 stars, NRIs)
    extra_rows = conn.execute(
        """
        SELECT * FROM baseball_players
        WHERE roster_status != '' OR roster_source != '' OR role_tag != '' OR lineup_slot IS NOT NULL
        """
    ).fetchall()
    picks_map = {
        int(r["player_id"]): dict(r)
        for r in conn.execute("SELECT * FROM baseball_draft_picks WHERE draft_id = ?", (draft["id"],)).fetchall()
    }
    tags_map = {
        int(r["player_id"]): dict(r)
        for r in conn.execute("SELECT * FROM baseball_draft_state").fetchall()
    }
    exp_total, exp_map = _load_exposure_map(conn, include_archived=False)

    all_players: List[Dict[str, Any]] = list(projected_players)
    for row in extra_rows:
        pid = int(row["id"])
        if pid in seen_pids:
            continue
        r = dict(row)
        pk = picks_map.get(pid, {})
        tg = tags_map.get(pid, {})
        exp = exp_map.get(pid)
        all_players.append(
            {
                "player_id": pid,
                "mlbam_id": r.get("mlbam_id"),
                "fangraphs_id": r.get("fangraphs_id"),
                "name": r["name"],
                "team": r.get("team") or "",
                "positions": r.get("positions") or r.get("primary_pos") or "",
                "primary_pos": r.get("primary_pos") or "",
                "player_type": r.get("player_type") or "batter",
                "age": r.get("age"),
                "adp": r.get("adp"),
                "overall_rank": 0,
                "dollars": 0.0,
                "total_z": 0.0,
                "stats": {},
                "roster_status": r.get("roster_status") or "",
                "roster_status_desc": r.get("roster_status_desc") or "",
                "on_40_man": (bool(r["on_40_man"]) if r.get("on_40_man") is not None else None),
                "depth_pos": r.get("depth_pos") or "",
                "depth_order": r.get("depth_order"),
                "lineup_slot": r.get("lineup_slot"),
                "role_tag": r.get("role_tag") or "",
                "derived_role": "",
                "platoon_note": r.get("platoon_note") or "",
                "roster_source": r.get("roster_source") or "",
                "draft_status": pk.get("status") or "available",
                "tag": tg.get("tag") or "",
                "exposure_count": exp["count"] if exp else 0,
                "exposure_total_drafts": exp_total,
                "exposure_pct": exp["pct"] if exp else 0.0,
                "owned_draft_names": list(exp["draft_names"]) if exp else [],
                "breakout_score": None,
                "breakout_signal": "",
            }
        )

    roles_map = derive_roles_for_players(all_players)
    for p in all_players:
        pid = int(p["player_id"])
        if not p.get("derived_role"):
            p["derived_role"] = roles_map.get(pid, "")

    by_team: Dict[str, List[Dict[str, Any]]] = {abbr: [] for abbr in MLB_TEAMS_META.keys()}
    for p in all_players:
        abbr = canonical_team_abbr(p.get("team"))
        if abbr in by_team:
            by_team[abbr].append(p)

    clean_filter = canonical_team_abbr(team_filter) if team_filter and team_filter.upper() != "ALL" else ""
    div_rank = {div: i for i, div in enumerate(DIVISION_ORDER)}
    ordered_abbrs = sorted(
        MLB_TEAMS_META.keys(),
        key=lambda a: (div_rank.get(MLB_TEAMS_META[a]["division"], 99), a),
    )

    team_charts: List[Dict[str, Any]] = []
    all_il_players: List[Dict[str, Any]] = []
    synced_team_count = 0
    closer_committee_count = 0

    for abbr in ordered_abbrs:
        if clean_filter and abbr != clean_filter:
            continue
        meta = MLB_TEAMS_META[abbr]
        roster = by_team.get(abbr, [])
        if any(p.get("roster_source") for p in roster):
            synced_team_count += 1

        injured: List[Dict[str, Any]] = []
        minors_nri: List[Dict[str, Any]] = []
        healthy_bats: List[Dict[str, Any]] = []
        healthy_sps: List[Dict[str, Any]] = []
        healthy_rps: List[Dict[str, Any]] = []

        for p in roster:
            st = str(p.get("roster_status") or "").upper()
            on_40 = p.get("on_40_man")
            if is_il_status(st):
                injured.append(p)
            elif st in ("MIN", "NRI") or (on_40 is False and not st):
                minors_nri.append(p)
            elif p.get("player_type") == "batter":
                healthy_bats.append(p)
            elif _is_sp_profile(p):
                healthy_sps.append(p)
            else:
                healthy_rps.append(p)

        lineup_raw, bench_raw = _pick_team_lineup_and_bench(healthy_bats)
        rotation_raw = sorted(
            healthy_sps,
            key=lambda x: (
                int(x["derived_role"][2:]) if re.fullmatch(r"SP[1-6]", str(x.get("derived_role") or "")) else 99,
                -(_player_stat(x, "gs") * 5.0 + _player_stat(x, "ip")),
                -(float(x.get("total_z") or -99)),
            ),
        )
        rp_role_priority = {"CL": 0, "COMM": 1, "SU1": 2, "SU2": 3, "MR": 4}
        bullpen_raw = sorted(
            healthy_rps,
            key=lambda x: (
                rp_role_priority.get(str(x.get("derived_role") or ""), 5),
                -(_player_stat(x, "sv") * 3.0 + _player_stat(x, "hld")),
                -(float(x.get("total_z") or -99)),
            ),
        )
        injured.sort(
            key=lambda x: (
                int(x.get("overall_rank") or 9999),
                x["name"],
            )
        )
        minors_nri.sort(
            key=lambda x: (
                int(x.get("overall_rank") or 9999),
                x["name"],
            )
        )

        # Closer summary
        cls = [r for r in bullpen_raw if str(r.get("derived_role") or "") == "CL"]
        comms = [r for r in bullpen_raw if str(r.get("derived_role") or "") == "COMM"]
        if cls:
            c0 = cls[0]
            sv_v = int(round(_player_stat(c0, "sv")))
            closer_summary = f"Closer: {c0['name']}" + (f" ({sv_v} SV)" if sv_v else "")
        elif comms:
            closer_committee_count += 1
            names = " / ".join(r["name"].split()[-1] for r in comms[:3])
            closer_summary = f"Committee: {names}"
        elif bullpen_raw:
            closer_summary = f"Watch: {bullpen_raw[0]['name']}"
        else:
            closer_summary = "No closer data"

        il_dicts = [_to_depth_player_dict(x) for x in injured]
        all_il_players.extend(il_dicts)

        team_charts.append(
            {
                "team": abbr,
                "team_name": meta["team_name"],
                "league": meta["league"],
                "division": meta["division"],
                "park_factor": get_park_factor(abbr),
                "closer_summary": closer_summary,
                "il_count": len(il_dicts),
                "total_players": len(roster),
                "lineup": [_to_depth_player_dict(x) for x in lineup_raw],
                "bench": [_to_depth_player_dict(x) for x in bench_raw],
                "rotation": [_to_depth_player_dict(x) for x in rotation_raw],
                "bullpen": [_to_depth_player_dict(x) for x in bullpen_raw],
                "injured_list": il_dicts,
                "minors_nri": [_to_depth_player_dict(x) for x in minors_nri],
            }
        )

    all_il_players.sort(
        key=lambda x: (
            0 if x["roster_status"] == "IL-60" else 1 if "15" in x["roster_status"] else 2,
            x["overall_rank"] or 9999,
            x["adp"] or 9999.0,
            x["name"],
        )
    )

    last_mlb = conn.execute(
        "SELECT created_at FROM baseball_imports WHERE source_type = 'mlb_roster_sync' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    last_rr = conn.execute(
        "SELECT created_at FROM baseball_imports WHERE source_type = 'roster_resource' ORDER BY id DESC LIMIT 1"
    ).fetchone()

    return {
        "draft_id": draft["id"],
        "draft_name": draft["name"],
        "source": val["source"],
        "roster_last_synced": last_mlb["created_at"] if last_mlb else None,
        "roster_resource_imported_at": last_rr["created_at"] if last_rr else None,
        "synced_teams_count": synced_team_count,
        "total_il_players": len(all_il_players),
        "closer_committee_count": closer_committee_count,
        "teams": team_charts,
        "all_il_players": all_il_players,
    }
