import csv
from datetime import datetime, timezone
import io
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
import unicodedata

import requests

from .schema import get_league_settings

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept": "application/json, text/csv, */*",
}

_SUFFIX_RE = re.compile(r"\b(jr|sr|ii|iii|iv|v)\b", re.IGNORECASE)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]")


def normalize_player_name(name: str) -> str:
    raw = unicodedata.normalize("NFKD", str(name or ""))
    ascii_only = "".join(ch for ch in raw if not unicodedata.combining(ch))
    cleaned = _SUFFIX_RE.sub("", ascii_only.lower())
    return _NON_ALNUM_RE.sub("", cleaned)


def parse_baseball_ip(raw: Any) -> float:
    if raw is None or raw == "":
        return 0.0
    if isinstance(raw, (int, float)):
        val = float(raw)
        whole = int(val)
        frac = round(val - whole, 2)
        if abs(frac - 0.1) < 0.01:
            return whole + (1.0 / 3.0)
        if abs(frac - 0.2) < 0.01:
            return whole + (2.0 / 3.0)
        return val
    s = str(raw).strip()
    if not s:
        return 0.0
    if "." in s:
        left, right = s.split(".", 1)
        try:
            whole = int(left or 0)
            if right == "1":
                return whole + (1.0 / 3.0)
            if right == "2":
                return whole + (2.0 / 3.0)
        except ValueError:
            pass
    try:
        return float(s)
    except ValueError:
        return 0.0


def _to_float(val: Any) -> Optional[float]:
    if val is None or val == "" or val == ".---" or val == "-.--" or val == "---":
        return None
    try:
        return float(str(val).replace("%", "").strip())
    except (ValueError, TypeError):
        return None


def _to_int(val: Any) -> int:
    f = _to_float(val)
    return int(round(f)) if f is not None else 0


def _fetch_mlb_teams(timeout: int = 15) -> Dict[int, str]:
    try:
        resp = requests.get(
            "https://statsapi.mlb.com/api/v1/teams?sportId=1",
            headers=_HEADERS,
            timeout=timeout,
        )
        if resp.status_code != 200:
            return {}
        teams = resp.json().get("teams") or []
        out: Dict[int, str] = {}
        for t in teams:
            tid = t.get("id")
            abbr = t.get("abbreviation") or t.get("teamCode") or ""
            if tid and abbr:
                out[int(tid)] = str(abbr).upper()
        return out
    except Exception:
        return {}


def _fetch_mlb_bios(season: int, timeout: int = 15) -> Dict[int, Dict[str, Any]]:
    try:
        resp = requests.get(
            f"https://statsapi.mlb.com/api/v1/sports/1/players?season={season}",
            headers=_HEADERS,
            timeout=timeout,
        )
        if resp.status_code != 200:
            return {}
        people = resp.json().get("people") or []
        bios: Dict[int, Dict[str, Any]] = {}
        for p in people:
            pid = p.get("id")
            if not pid:
                continue
            pos = ((p.get("primaryPosition") or {}).get("abbreviation") or "").upper()
            if pos in ("LF", "CF", "RF"):
                pos = "OF"
            bios[int(pid)] = {
                "age": p.get("currentAge"),
                "bats": ((p.get("batSide") or {}).get("code") or ""),
                "throws": ((p.get("pitchHand") or {}).get("code") or ""),
                "primary_pos": pos,
            }
        return bios
    except Exception:
        return {}


def _fetch_mlb_season_splits(season: int, group: str, timeout: int = 20) -> List[Dict[str, Any]]:
    url = (
        f"https://statsapi.mlb.com/api/v1/stats"
        f"?stats=season&group={group}&season={season}&playerPool=ALL&limit=1500&sportId=1"
    )
    resp = requests.get(url, headers=_HEADERS, timeout=timeout)
    resp.raise_for_status()
    stats_blocks = resp.json().get("stats") or []
    if not stats_blocks:
        return []
    return stats_blocks[0].get("splits") or []


def _to_pct(val: Any) -> Optional[float]:
    if val is None or val == "" or val == ".---" or val == "-.--" or val == "---":
        return None
    s = str(val).strip()
    had_pct = s.endswith("%")
    num = _to_float(s)
    if num is None:
        return None
    if not had_pct and -1.0 < num < 1.0 and num != 0.0:
        return round(num * 100.0, 1)
    return round(num, 1)


def _fetch_mlb_h2_splits(season: int, group: str, timeout: int = 15) -> Dict[int, Dict[str, Any]]:
    try:
        url = (
            f"https://statsapi.mlb.com/api/v1/stats"
            f"?stats=byDateRange&group={group}&season={season}"
            f"&startDate={season}-07-15&endDate={season}-10-05&playerPool=ALL&limit=1500&sportId=1"
        )
        resp = requests.get(url, headers=_HEADERS, timeout=timeout)
        if resp.status_code != 200:
            return {}
        stats_blocks = resp.json().get("stats") or []
        if not stats_blocks:
            return {}
        out: Dict[int, Dict[str, Any]] = {}
        for sp in stats_blocks[0].get("splits") or []:
            pid = (sp.get("player") or {}).get("id")
            st = sp.get("stat") or {}
            if pid and st:
                out[int(pid)] = st
        return out
    except Exception:
        return {}


def _fetch_savant_csv(url: str, timeout: int = 20) -> Dict[int, Dict[str, Any]]:
    resp = requests.get(url, headers=_HEADERS, timeout=timeout)
    resp.raise_for_status()
    text = resp.content.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    by_mlbam: Dict[int, Dict[str, Any]] = {}
    for row in reader:
        norm_row = {str(k or "").strip().lower(): v for k, v in row.items()}
        pid = _to_float(norm_row.get("player_id") or norm_row.get("mlbam_id") or norm_row.get("id"))
        if pid is None:
            continue
        by_mlbam[int(pid)] = norm_row
    return by_mlbam


def _upsert_player(
    conn: sqlite3.Connection,
    *,
    mlbam_id: Optional[int],
    name: str,
    team: str,
    positions: str,
    primary_pos: str,
    player_type: str,
    age: Optional[int],
    bats: str,
    throws: str,
    now_iso: str,
) -> int:
    name_norm = normalize_player_name(name)
    row = None
    if mlbam_id is not None:
        row = conn.execute(
            "SELECT * FROM baseball_players WHERE mlbam_id = ?",
            (mlbam_id,),
        ).fetchone()
    if row is None:
        row = conn.execute(
            "SELECT * FROM baseball_players WHERE name_norm = ? AND player_type = ?",
            (name_norm, player_type),
        ).fetchone()

    if row is not None:
        is_cross_type = str(row["player_type"] or "") != str(player_type or "")
        if is_cross_type:
            existing_parts = [p.strip() for p in str(row["positions"] or "").split(",") if p.strip()]
            for p in (positions or "").split(","):
                pc = p.strip()
                if pc and pc not in existing_parts:
                    existing_parts.append(pc)
            final_pos = ",".join(existing_parts) or str(row["positions"] or primary_pos)
            final_primary = str(row["primary_pos"] or primary_pos or final_pos)
        else:
            final_pos = positions or row["positions"] or primary_pos
            final_primary = primary_pos or row["primary_pos"] or final_pos
        conn.execute(
            """
            UPDATE baseball_players
            SET mlbam_id = COALESCE(?, mlbam_id),
                name = ?,
                name_norm = ?,
                team = CASE WHEN ? != '' THEN ? ELSE team END,
                positions = CASE WHEN ? != '' THEN ? ELSE positions END,
                primary_pos = CASE WHEN ? != '' THEN ? ELSE primary_pos END,
                age = COALESCE(?, age),
                bats = CASE WHEN ? != '' THEN ? ELSE bats END,
                throws = CASE WHEN ? != '' THEN ? ELSE throws END,
                updated_at = ?
            WHERE id = ?
            """,
            (
                mlbam_id,
                name,
                name_norm,
                team,
                team,
                final_pos,
                final_pos,
                final_primary,
                final_primary,
                age,
                bats,
                bats,
                throws,
                throws,
                now_iso,
                row["id"],
            ),
        )
        return int(row["id"])

    cur = conn.execute(
        """
        INSERT INTO baseball_players (
            mlbam_id, name, name_norm, team, positions, primary_pos,
            player_type, age, bats, throws, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            mlbam_id,
            name,
            name_norm,
            team,
            positions or primary_pos,
            primary_pos or positions,
            player_type,
            age,
            bats,
            throws,
            now_iso,
        ),
    )
    return int(cur.lastrowid)


def _estimate_qs(gs: int, ip: float, era: Optional[float]) -> float:
    if gs <= 0 or ip <= 0:
        return 0.0
    ip_per_gs = ip / gs
    if ip_per_gs < 4.5:
        return 0.0
    era_val = era if era is not None else 4.20
    # Empirical MLB starter quality start rate scales with depth per start and ERA
    length_factor = max(0.25, min(0.85, (ip_per_gs - 4.0) / 2.6))
    run_factor = max(0.30, min(0.92, 1.0 - max(0.0, era_val - 2.20) * 0.14))
    rate = max(0.15, min(0.82, 0.5 * length_factor + 0.5 * run_factor))
    return round(gs * rate, 1)


def generate_statcast_marcel_projections(
    conn: sqlite3.Connection,
    source_season: int,
    target_season: int,
) -> int:
    now_iso = datetime.now(timezone.utc).isoformat()
    rows = conn.execute(
        """
        SELECT s.*, p.age, p.adp
        FROM baseball_season_stats s
        JOIN baseball_players p ON p.id = s.player_id
        WHERE s.season = ?
        """,
        (source_season,),
    ).fetchall()

    count = 0
    for r in rows:
        age = r["age"]
        if age is None:
            age_factor = 1.0
        elif age <= 26:
            age_factor = 1.04
        elif age <= 29:
            age_factor = 1.01
        elif age <= 32:
            age_factor = 0.97
        else:
            age_factor = 0.93

        if r["player_type"] == "batter":
            pa = float(r["pa"] or 0)
            if pa < 35:
                continue
            proj_pa = round(min(680.0, 0.78 * pa + 0.22 * 520.0), 0)
            proj_ab = round(proj_pa * (float(r["ab"] or 0) / max(pa, 1.0)), 0)
            proj_ab = max(1.0, min(proj_pa, proj_ab if proj_ab > 0 else proj_pa * 0.89))

            actual_avg = float(r["avg"] if r["avg"] is not None else 0.245)
            xba = r["xba"]
            blended_avg = (0.60 * actual_avg + 0.40 * float(xba)) if xba is not None else actual_avg
            proj_avg = round((0.75 * blended_avg + 0.25 * 0.248) * (0.98 + 0.02 * age_factor), 3)

            actual_obp = float(r["obp"] if r["obp"] is not None else (proj_avg + 0.070))
            obp_delta = (float(xba) - actual_avg) * 0.7 if xba is not None else 0.0
            proj_obp = round(max(proj_avg + 0.02, 0.75 * (actual_obp + obp_delta) + 0.25 * 0.318), 3)

            actual_slg = float(r["slg"] if r["slg"] is not None else 0.400)
            xslg = r["xslg"]
            blended_slg = (0.60 * actual_slg + 0.40 * float(xslg)) if xslg is not None else actual_slg
            proj_slg = round(max(proj_avg, (0.75 * blended_slg + 0.25 * 0.405) * age_factor), 3)
            proj_ops = round(proj_obp + proj_slg, 3)

            hr_rate = float(r["hr"] or 0) / max(pa, 1.0)
            if xslg is not None and actual_slg > 0:
                hr_rate *= max(0.85, min(1.20, float(xslg) / actual_slg))
            proj_hr = round(max(0.0, proj_pa * (0.78 * hr_rate + 0.22 * 0.030) * age_factor), 1)
            proj_r = round(max(0.0, proj_pa * (0.78 * (float(r["r"] or 0) / max(pa, 1.0)) + 0.22 * 0.120)), 1)
            proj_rbi = round(max(0.0, proj_pa * (0.78 * (float(r["rbi"] or 0) / max(pa, 1.0)) + 0.22 * 0.118)), 1)
            sb_age_adj = 1.02 if (age is not None and age <= 27) else (0.92 if (age is not None and age >= 32) else 0.98)
            proj_sb = round(max(0.0, proj_pa * (0.78 * (float(r["sb"] or 0) / max(pa, 1.0)) + 0.22 * 0.018) * sb_age_adj), 1)
            proj_h = round(proj_ab * proj_avg, 1)
            proj_woba = r["xwoba"] if r["xwoba"] is not None else r["woba"]
            if proj_woba is None:
                proj_woba = round(0.45 * proj_obp + 0.26 * proj_slg, 3)

            conn.execute(
                """
                INSERT INTO baseball_projections (
                    player_id, system_name, season, player_type,
                    g, pa, ab, r, h, hr, rbi, sb, avg, obp, slg, ops, woba, adp, updated_at
                ) VALUES (?, 'Statcast-Marcel', ?, 'batter', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(player_id, system_name, season, player_type) DO UPDATE SET
                    g = excluded.g, pa = excluded.pa, ab = excluded.ab,
                    r = excluded.r, h = excluded.h, hr = excluded.hr,
                    rbi = excluded.rbi, sb = excluded.sb, avg = excluded.avg,
                    obp = excluded.obp, slg = excluded.slg, ops = excluded.ops,
                    woba = excluded.woba, adp = excluded.adp, updated_at = excluded.updated_at
                """,
                (
                    r["player_id"],
                    target_season,
                    round(proj_pa / 4.2, 0),
                    proj_pa,
                    proj_ab,
                    proj_r,
                    proj_h,
                    proj_hr,
                    proj_rbi,
                    proj_sb,
                    proj_avg,
                    proj_obp,
                    proj_slg,
                    proj_ops,
                    round(float(proj_woba), 3),
                    r["adp"],
                    now_iso,
                ),
            )
            count += 1
        else:
            ip = float(r["ip"] or 0)
            if ip < 15:
                continue
            gs = int(r["gs"] or 0)
            is_sp = gs >= 5 or (gs > 0 and (ip / gs) >= 3.2)
            target_ip_mean = 165.0 if is_sp else 62.0
            proj_ip = round(min(215.0 if is_sp else 85.0, 0.72 * ip + 0.28 * target_ip_mean), 1)
            proj_gs = round(proj_ip / max(5.2, ip / max(gs, 1)), 0) if is_sp else 0.0

            actual_era = float(r["era"] if r["era"] is not None else 4.10)
            xera = r["xera"]
            blended_era = (0.55 * actual_era + 0.45 * float(xera)) if xera is not None else actual_era
            proj_era = round(max(1.80, min(6.20, (0.72 * blended_era + 0.28 * 4.05) / max(0.95, min(1.03, age_factor)))), 2)

            actual_whip = float(r["whip"] if r["whip"] is not None else 1.25)
            whip_adj = (proj_era - actual_era) * 0.07
            proj_whip = round(max(0.80, min(1.70, 0.74 * (actual_whip + whip_adj) + 0.26 * 1.24)), 2)

            k_rate = float(r["k"] or 0) / max(ip, 1.0)
            proj_k = round(max(0.0, proj_ip * (0.78 * k_rate + 0.22 * 0.96)), 1)
            proj_er = round(proj_era * proj_ip / 9.0, 1)
            proj_bb = round(max(0.0, proj_ip * (0.75 * (float(r["bb_allowed"] or 0) / max(ip, 1.0)) + 0.25 * 0.33)), 1)
            proj_ha = round(max(0.0, proj_whip * proj_ip - proj_bb), 1)
            proj_k9 = round(proj_k * 9.0 / max(proj_ip, 1.0), 2)

            w_rate = float(r["w"] or 0) / max(ip, 1.0)
            proj_w = round(max(0.0, proj_ip * (0.65 * w_rate + 0.35 * (0.068 if is_sp else 0.055))), 1)
            proj_qs = _estimate_qs(int(proj_gs), proj_ip, proj_era) if is_sp else 0.0
            proj_sv = round(float(r["sv"] or 0) * (proj_ip / max(ip, 1.0)), 1) if not is_sp else 0.0
            proj_hld = round(float(r["hld"] or 0) * (proj_ip / max(ip, 1.0)), 1) if not is_sp else 0.0

            conn.execute(
                """
                INSERT INTO baseball_projections (
                    player_id, system_name, season, player_type,
                    gs, ip, w, qs, sv, hld, er, hits_allowed, bb_allowed, k,
                    era, whip, k9, k_bb_pct, adp, updated_at
                ) VALUES (?, 'Statcast-Marcel', ?, 'pitcher', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(player_id, system_name, season, player_type) DO UPDATE SET
                    gs = excluded.gs, ip = excluded.ip, w = excluded.w, qs = excluded.qs,
                    sv = excluded.sv, hld = excluded.hld, er = excluded.er,
                    hits_allowed = excluded.hits_allowed, bb_allowed = excluded.bb_allowed,
                    k = excluded.k, era = excluded.era, whip = excluded.whip,
                    k9 = excluded.k9, k_bb_pct = excluded.k_bb_pct, adp = excluded.adp,
                    updated_at = excluded.updated_at
                """,
                (
                    r["player_id"],
                    target_season,
                    proj_gs,
                    proj_ip,
                    proj_w,
                    proj_qs,
                    proj_sv,
                    proj_hld,
                    proj_er,
                    proj_ha,
                    proj_bb,
                    proj_k,
                    proj_era,
                    proj_whip,
                    proj_k9,
                    r["k_bb_pct"],
                    r["adp"],
                    now_iso,
                ),
            )
            count += 1

    conn.commit()
    return count


def _fetch_savant_bundle(
    season: int,
    warnings: List[str],
    include_full: bool = True,
) -> Dict[str, Dict[int, Dict[str, Any]]]:
    savant_urls: List[Tuple[str, str]] = [
        ("bat_exp", f"https://baseballsavant.mlb.com/leaderboard/expected_statistics?type=batter&year={season}&position=&team=&min=25&csv=true"),
        ("pit_exp", f"https://baseballsavant.mlb.com/leaderboard/expected_statistics?type=pitcher&year={season}&position=&team=&min=25&csv=true"),
        ("bat_bb", f"https://baseballsavant.mlb.com/leaderboard/statcast?type=batter&year={season}&position=&team=&min=25&csv=true"),
        ("pit_bb", f"https://baseballsavant.mlb.com/leaderboard/statcast?type=pitcher&year={season}&position=&team=&min=25&csv=true"),
        ("bat_track", f"https://baseballsavant.mlb.com/leaderboard/bat-tracking?minSwings=25&minGroupPitches=1&seasonStart={season}&seasonEnd={season}&type=batter&csv=true"),
        ("bat_custom", f"https://baseballsavant.mlb.com/leaderboard/custom?year={season}&type=batter&filter=&min=25&selections=k_percent,bb_percent,whiff_percent,oz_swing_percent,iz_contact_percent,pull_percent,max_hit_speed&chart=false&r=no&csv=true"),
        ("pit_custom", f"https://baseballsavant.mlb.com/leaderboard/custom?year={season}&type=pitcher&filter=&min=25&selections=k_percent,bb_percent,whiff_percent,oz_swing_percent,fastball_avg_speed,f_strike_percent,groundballs_percent&chart=false&r=no&csv=true"),
    ]
    if include_full:
        savant_urls.append(
            ("sprint", f"https://baseballsavant.mlb.com/leaderboard/sprint_speed?min_season={season}&max_season={season}&position=&team=&min=10&csv=true")
        )

    bundle: Dict[str, Dict[int, Dict[str, Any]]] = {
        "bat_exp": {},
        "pit_exp": {},
        "bat_bb": {},
        "pit_bb": {},
        "bat_track": {},
        "bat_custom": {},
        "pit_custom": {},
        "sprint": {},
    }
    for key, url in savant_urls:
        try:
            bundle[key] = _fetch_savant_csv(url)
        except Exception as exc:
            warnings.append(f"Statcast ({season} {key}) unavailable: {exc}")
    return bundle


def _ingest_season_stats(
    conn: sqlite3.Connection,
    *,
    season: int,
    bat_splits: List[Dict[str, Any]],
    pit_splits: List[Dict[str, Any]],
    bios: Dict[int, Dict[str, Any]],
    team_map: Dict[int, str],
    savant: Dict[str, Dict[int, Dict[str, Any]]],
    h2_bat: Dict[int, Dict[str, Any]],
    h2_pit: Dict[int, Dict[str, Any]],
    now_iso: str,
) -> Dict[str, int]:
    bat_count = 0
    pit_count = 0
    sc_bat_matched = 0
    sc_pit_matched = 0
    bat_track_matched = 0
    sprint_matched = 0
    h2_matched = 0

    savant_bat_exp = savant.get("bat_exp", {})
    savant_pit_exp = savant.get("pit_exp", {})
    savant_bat_bb = savant.get("bat_bb", {})
    savant_pit_bb = savant.get("pit_bb", {})
    savant_bat_track = savant.get("bat_track", {})
    savant_bat_custom = savant.get("bat_custom", {})
    savant_pit_custom = savant.get("pit_custom", {})
    savant_sprint = savant.get("sprint", {})

    for sp in bat_splits:
        player = sp.get("player") or {}
        st = sp.get("stat") or {}
        mlbam_id = player.get("id")
        name = (player.get("fullName") or "").strip()
        if not name:
            continue
        pa = _to_int(st.get("plateAppearances"))
        ab = _to_int(st.get("atBats"))
        if pa < 20 and ab < 20:
            continue

        team_info = sp.get("team") or {}
        team_abbr = team_map.get(int(team_info["id"]), "") if team_info.get("id") else str(team_info.get("abbreviation") or "").upper()
        pos_abbr = ((sp.get("position") or {}).get("abbreviation") or "").upper()
        if pos_abbr in ("LF", "CF", "RF"):
            pos_abbr = "OF"
        bio = bios.get(int(mlbam_id), {}) if mlbam_id else {}
        primary_pos = pos_abbr or bio.get("primary_pos") or "OF"
        if primary_pos == "P":
            primary_pos = "UTIL"

        pid = _upsert_player(
            conn,
            mlbam_id=int(mlbam_id) if mlbam_id else None,
            name=name,
            team=team_abbr,
            positions=primary_pos,
            primary_pos=primary_pos,
            player_type="batter",
            age=bio.get("age"),
            bats=bio.get("bats", ""),
            throws=bio.get("throws", ""),
            now_iso=now_iso,
        )

        mid = int(mlbam_id) if mlbam_id else 0
        sc_exp = savant_bat_exp.get(mid, {}) if mid else {}
        sc_bb = savant_bat_bb.get(mid, {}) if mid else {}
        sc_bt = savant_bat_track.get(mid, {}) if mid else {}
        sc_cu = savant_bat_custom.get(mid, {}) if mid else {}
        sc_sp = savant_sprint.get(mid, {}) if mid else {}
        h2 = h2_bat.get(mid, {}) if mid else {}

        if sc_exp or sc_bb:
            sc_bat_matched += 1
        if sc_bt:
            bat_track_matched += 1
        if sc_sp:
            sprint_matched += 1
        if h2:
            h2_matched += 1

        avg = _to_float(st.get("avg"))
        obp = _to_float(st.get("obp"))
        slg = _to_float(st.get("slg"))
        ops = _to_float(st.get("ops"))
        if ops is None and obp is not None and slg is not None:
            ops = round(obp + slg, 3)
        bb = _to_float(st.get("baseOnBalls")) or 0.0
        so = _to_float(st.get("strikeOuts")) or 0.0
        k_pct = round((so / pa) * 100.0, 1) if pa > 0 else _to_pct(sc_cu.get("k_percent"))
        bb_pct = round((bb / pa) * 100.0, 1) if pa > 0 else _to_pct(sc_cu.get("bb_percent"))

        xba = _to_float(sc_exp.get("est_ba") or sc_exp.get("xba"))
        xslg = _to_float(sc_exp.get("est_slg") or sc_exp.get("xslg"))
        xwoba = _to_float(sc_exp.get("est_woba") or sc_exp.get("xwoba"))
        woba = _to_float(sc_exp.get("woba"))
        barrel_pct = _to_float(sc_bb.get("brl_percent") or sc_bb.get("barrel_batted_rate"))
        hard_hit_pct = _to_float(sc_bb.get("ev95percent") or sc_bb.get("hard_hit_percent"))
        avg_ev = _to_float(sc_bb.get("avg_hit_speed") or sc_bb.get("launch_speed"))
        sweet_spot_pct = _to_float(sc_bb.get("anglesweetspotpercent") or sc_bb.get("sweet_spot_percent"))

        bat_speed = _to_float(sc_bt.get("avg_bat_speed") or sc_bt.get("bat_speed"))
        fast_swing_pct = _to_pct(sc_bt.get("fast_swing_rate") or sc_bt.get("fast_swing_pct"))
        squared_up_pct = _to_pct(sc_bt.get("squared_up_per_swing") or sc_bt.get("squared_up_rate"))
        blast_pct = _to_pct(sc_bt.get("blast_per_swing") or sc_bt.get("blast_rate"))
        max_ev = _to_float(sc_cu.get("max_hit_speed") or sc_bb.get("max_hit_speed"))
        whiff_pct = _to_pct(sc_cu.get("whiff_percent") or sc_bt.get("whiff_percent"))
        chase_pct = _to_pct(sc_cu.get("oz_swing_percent"))
        z_contact_pct = _to_pct(sc_cu.get("iz_contact_percent"))
        pull_pct = _to_pct(sc_cu.get("pull_percent"))
        sprint_speed = _to_float(sc_sp.get("sprint_speed"))

        h2_pa = _to_int(h2.get("plateAppearances")) if h2 else None
        h2_ops = _to_float(h2.get("ops")) if h2 else None
        if h2 and h2_ops is None:
            h2_obp = _to_float(h2.get("obp"))
            h2_slg = _to_float(h2.get("slg"))
            if h2_obp is not None and h2_slg is not None:
                h2_ops = round(h2_obp + h2_slg, 3)
        h2_hr = _to_float(h2.get("homeRuns")) if h2 else None
        h2_sb = _to_float(h2.get("stolenBases")) if h2 else None
        h2_so = _to_float(h2.get("strikeOuts")) if h2 else None
        h2_k_pct = round((h2_so / h2_pa) * 100.0, 1) if (h2_pa and h2_pa > 0 and h2_so is not None) else None

        conn.execute(
            """
            INSERT INTO baseball_season_stats (
                player_id, season, player_type,
                g, pa, ab, r, h, hr, rbi, sb, bb, so,
                avg, obp, slg, ops, babip, woba, k_pct, bb_pct,
                xba, xslg, xwoba, barrel_pct, hard_hit_pct, avg_ev, sweet_spot_pct,
                bat_speed, fast_swing_pct, squared_up_pct, blast_pct, max_ev,
                whiff_pct, chase_pct, z_contact_pct, pull_pct, sprint_speed,
                h2_pa, h2_ops, h2_hr, h2_sb, h2_k_pct,
                updated_at
            ) VALUES (?, ?, 'batter', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(player_id, season, player_type) DO UPDATE SET
                g = excluded.g, pa = excluded.pa, ab = excluded.ab,
                r = excluded.r, h = excluded.h, hr = excluded.hr,
                rbi = excluded.rbi, sb = excluded.sb, bb = excluded.bb, so = excluded.so,
                avg = excluded.avg, obp = excluded.obp, slg = excluded.slg, ops = excluded.ops,
                babip = COALESCE(excluded.babip, baseball_season_stats.babip),
                woba = COALESCE(excluded.woba, baseball_season_stats.woba),
                k_pct = COALESCE(excluded.k_pct, baseball_season_stats.k_pct),
                bb_pct = COALESCE(excluded.bb_pct, baseball_season_stats.bb_pct),
                xba = COALESCE(excluded.xba, baseball_season_stats.xba),
                xslg = COALESCE(excluded.xslg, baseball_season_stats.xslg),
                xwoba = COALESCE(excluded.xwoba, baseball_season_stats.xwoba),
                barrel_pct = COALESCE(excluded.barrel_pct, baseball_season_stats.barrel_pct),
                hard_hit_pct = COALESCE(excluded.hard_hit_pct, baseball_season_stats.hard_hit_pct),
                avg_ev = COALESCE(excluded.avg_ev, baseball_season_stats.avg_ev),
                sweet_spot_pct = COALESCE(excluded.sweet_spot_pct, baseball_season_stats.sweet_spot_pct),
                bat_speed = COALESCE(excluded.bat_speed, baseball_season_stats.bat_speed),
                fast_swing_pct = COALESCE(excluded.fast_swing_pct, baseball_season_stats.fast_swing_pct),
                squared_up_pct = COALESCE(excluded.squared_up_pct, baseball_season_stats.squared_up_pct),
                blast_pct = COALESCE(excluded.blast_pct, baseball_season_stats.blast_pct),
                max_ev = COALESCE(excluded.max_ev, baseball_season_stats.max_ev),
                whiff_pct = COALESCE(excluded.whiff_pct, baseball_season_stats.whiff_pct),
                chase_pct = COALESCE(excluded.chase_pct, baseball_season_stats.chase_pct),
                z_contact_pct = COALESCE(excluded.z_contact_pct, baseball_season_stats.z_contact_pct),
                pull_pct = COALESCE(excluded.pull_pct, baseball_season_stats.pull_pct),
                sprint_speed = COALESCE(excluded.sprint_speed, baseball_season_stats.sprint_speed),
                h2_pa = COALESCE(excluded.h2_pa, baseball_season_stats.h2_pa),
                h2_ops = COALESCE(excluded.h2_ops, baseball_season_stats.h2_ops),
                h2_hr = COALESCE(excluded.h2_hr, baseball_season_stats.h2_hr),
                h2_sb = COALESCE(excluded.h2_sb, baseball_season_stats.h2_sb),
                h2_k_pct = COALESCE(excluded.h2_k_pct, baseball_season_stats.h2_k_pct),
                updated_at = excluded.updated_at
            """,
            (
                pid,
                season,
                _to_int(st.get("gamesPlayed")),
                pa,
                ab,
                _to_float(st.get("runs")) or 0.0,
                _to_float(st.get("hits")) or 0.0,
                _to_float(st.get("homeRuns")) or 0.0,
                _to_float(st.get("rbi")) or 0.0,
                _to_float(st.get("stolenBases")) or 0.0,
                bb,
                so,
                avg,
                obp,
                slg,
                ops,
                _to_float(st.get("babip")),
                woba,
                k_pct,
                bb_pct,
                xba,
                xslg,
                xwoba,
                barrel_pct,
                hard_hit_pct,
                avg_ev,
                sweet_spot_pct,
                bat_speed,
                fast_swing_pct,
                squared_up_pct,
                blast_pct,
                max_ev,
                whiff_pct,
                chase_pct,
                z_contact_pct,
                pull_pct,
                sprint_speed,
                h2_pa,
                h2_ops,
                h2_hr,
                h2_sb,
                h2_k_pct,
                now_iso,
            ),
        )
        bat_count += 1

    for sp in pit_splits:
        player = sp.get("player") or {}
        st = sp.get("stat") or {}
        mlbam_id = player.get("id")
        name = (player.get("fullName") or "").strip()
        if not name:
            continue
        ip = parse_baseball_ip(st.get("inningsPitched"))
        if ip < 10.0:
            continue

        gs = _to_int(st.get("gamesStarted"))
        sv = _to_float(st.get("saves")) or 0.0
        hld = _to_float(st.get("holds")) or 0.0
        is_sp = gs >= 5 or (gs > 0 and (ip / gs) >= 3.2)
        pos_tag = "SP" if is_sp else "RP"

        team_info = sp.get("team") or {}
        team_abbr = team_map.get(int(team_info["id"]), "") if team_info.get("id") else str(team_info.get("abbreviation") or "").upper()
        bio = bios.get(int(mlbam_id), {}) if mlbam_id else {}

        pid = _upsert_player(
            conn,
            mlbam_id=int(mlbam_id) if mlbam_id else None,
            name=name,
            team=team_abbr,
            positions=pos_tag,
            primary_pos=pos_tag,
            player_type="pitcher",
            age=bio.get("age"),
            bats=bio.get("bats", ""),
            throws=bio.get("throws", ""),
            now_iso=now_iso,
        )

        mid = int(mlbam_id) if mlbam_id else 0
        sc_exp = savant_pit_exp.get(mid, {}) if mid else {}
        sc_bb = savant_pit_bb.get(mid, {}) if mid else {}
        sc_cu = savant_pit_custom.get(mid, {}) if mid else {}
        h2 = h2_pit.get(mid, {}) if mid else {}

        if sc_exp or sc_bb:
            sc_pit_matched += 1
        if h2:
            h2_matched += 1

        era = _to_float(st.get("era"))
        whip = _to_float(st.get("whip"))
        k = _to_float(st.get("strikeOuts")) or 0.0
        bb_allowed = _to_float(st.get("baseOnBalls")) or 0.0
        ha = _to_float(st.get("hits")) or 0.0
        er = _to_float(st.get("earnedRuns"))
        if er is None and era is not None:
            er = round(era * ip / 9.0, 1)
        k9 = _to_float(st.get("strikeoutsPer9Inn"))
        if k9 is None and ip > 0:
            k9 = round(k * 9.0 / ip, 2)
        bb9 = _to_float(st.get("walksPer9Inn"))
        if bb9 is None and ip > 0:
            bb9 = round(bb_allowed * 9.0 / ip, 2)
        bf = _to_float(st.get("battersFaced"))
        k_pct = round((k / bf) * 100.0, 1) if (bf and bf > 0) else _to_pct(sc_cu.get("k_percent"))
        bb_pct = round((bb_allowed / bf) * 100.0, 1) if (bf and bf > 0) else _to_pct(sc_cu.get("bb_percent"))
        k_bb_pct = round(((k - bb_allowed) / bf) * 100.0, 1) if (bf and bf > 0) else (
            round(k_pct - bb_pct, 1) if (k_pct is not None and bb_pct is not None) else None
        )
        qs = _estimate_qs(gs, ip, era) if is_sp else 0.0

        xera = _to_float(sc_exp.get("xera"))
        barrel_pct = _to_float(sc_bb.get("brl_percent") or sc_bb.get("barrel_batted_rate"))
        hard_hit_pct = _to_float(sc_bb.get("ev95percent") or sc_bb.get("hard_hit_percent"))
        avg_ev = _to_float(sc_bb.get("avg_hit_speed") or sc_bb.get("launch_speed"))
        fb_velo = _to_float(sc_cu.get("fastball_avg_speed"))
        whiff_pct = _to_pct(sc_cu.get("whiff_percent"))
        chase_pct = _to_pct(sc_cu.get("oz_swing_percent"))
        gb_pct = _to_pct(sc_cu.get("groundballs_percent"))
        f_strike_pct = _to_pct(sc_cu.get("f_strike_percent"))

        h2_ip = parse_baseball_ip(h2.get("inningsPitched")) if h2 else None
        h2_era = _to_float(h2.get("era")) if h2 else None
        h2_k = _to_float(h2.get("strikeOuts")) if h2 else None
        h2_bb = _to_float(h2.get("baseOnBalls")) if h2 else None
        h2_bf = _to_float(h2.get("battersFaced")) if h2 else None
        h2_k_bb_pct = (
            round(((h2_k - h2_bb) / h2_bf) * 100.0, 1)
            if (h2_bf and h2_bf > 0 and h2_k is not None and h2_bb is not None)
            else None
        )

        conn.execute(
            """
            INSERT INTO baseball_season_stats (
                player_id, season, player_type,
                gs, ip, w, l, qs, sv, hld, er, hits_allowed, bb_allowed, k,
                era, whip, k9, bb9, k_pct, bb_pct, k_bb_pct,
                xera, barrel_pct, hard_hit_pct, avg_ev,
                fb_velo, whiff_pct, chase_pct, gb_pct, f_strike_pct,
                h2_ip, h2_era, h2_k_bb_pct,
                updated_at
            ) VALUES (?, ?, 'pitcher', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(player_id, season, player_type) DO UPDATE SET
                gs = excluded.gs, ip = excluded.ip, w = excluded.w, l = excluded.l,
                qs = excluded.qs, sv = excluded.sv, hld = excluded.hld,
                er = excluded.er, hits_allowed = excluded.hits_allowed, bb_allowed = excluded.bb_allowed,
                k = excluded.k, era = excluded.era, whip = excluded.whip,
                k9 = excluded.k9, bb9 = excluded.bb9,
                k_pct = COALESCE(excluded.k_pct, baseball_season_stats.k_pct),
                bb_pct = COALESCE(excluded.bb_pct, baseball_season_stats.bb_pct),
                k_bb_pct = COALESCE(excluded.k_bb_pct, baseball_season_stats.k_bb_pct),
                xera = COALESCE(excluded.xera, baseball_season_stats.xera),
                barrel_pct = COALESCE(excluded.barrel_pct, baseball_season_stats.barrel_pct),
                hard_hit_pct = COALESCE(excluded.hard_hit_pct, baseball_season_stats.hard_hit_pct),
                avg_ev = COALESCE(excluded.avg_ev, baseball_season_stats.avg_ev),
                fb_velo = COALESCE(excluded.fb_velo, baseball_season_stats.fb_velo),
                whiff_pct = COALESCE(excluded.whiff_pct, baseball_season_stats.whiff_pct),
                chase_pct = COALESCE(excluded.chase_pct, baseball_season_stats.chase_pct),
                gb_pct = COALESCE(excluded.gb_pct, baseball_season_stats.gb_pct),
                f_strike_pct = COALESCE(excluded.f_strike_pct, baseball_season_stats.f_strike_pct),
                h2_ip = COALESCE(excluded.h2_ip, baseball_season_stats.h2_ip),
                h2_era = COALESCE(excluded.h2_era, baseball_season_stats.h2_era),
                h2_k_bb_pct = COALESCE(excluded.h2_k_bb_pct, baseball_season_stats.h2_k_bb_pct),
                updated_at = excluded.updated_at
            """,
            (
                pid,
                season,
                gs,
                round(ip, 2),
                _to_float(st.get("wins")) or 0.0,
                _to_float(st.get("losses")) or 0.0,
                qs,
                sv,
                hld,
                er or 0.0,
                ha,
                bb_allowed,
                k,
                era,
                whip,
                k9,
                bb9,
                k_pct,
                bb_pct,
                k_bb_pct,
                xera,
                barrel_pct,
                hard_hit_pct,
                avg_ev,
                fb_velo,
                whiff_pct,
                chase_pct,
                gb_pct,
                f_strike_pct,
                round(h2_ip, 2) if h2_ip else None,
                h2_era,
                h2_k_bb_pct,
                now_iso,
            ),
        )
        pit_count += 1

    return {
        "batters_synced": bat_count,
        "pitchers_synced": pit_count,
        "statcast_batters_matched": sc_bat_matched,
        "statcast_pitchers_matched": sc_pit_matched,
        "bat_tracking_matched": bat_track_matched,
        "sprint_speed_matched": sprint_matched,
        "h2_splits_matched": h2_matched,
    }


def _sync_rosters_best_effort(conn: sqlite3.Connection, warnings: List[str]) -> Dict[str, int]:
    try:
        from .rosters import sync_mlb_rosters

        res = sync_mlb_rosters(conn)
        warnings.extend(res.get("warnings") or [])
        return {
            "rosters_synced": int(res.get("players_matched", 0)) + int(res.get("players_created", 0)),
            "il_players_synced": int(res.get("il_count", 0)),
        }
    except Exception as exc:
        warnings.append(f"Roster/IL sync skipped: {exc}")
        return {"rosters_synced": 0, "il_players_synced": 0}


def sync_mlb_and_statcast(conn: sqlite3.Connection, season: Optional[int] = None) -> Dict[str, Any]:
    settings = get_league_settings(conn)
    candidate_seasons = [int(season)] if season else [int(settings.get("active_season") or 2026), 2025, 2024]
    seen_s: List[int] = []
    for s in candidate_seasons:
        if s not in seen_s:
            seen_s.append(s)

    warnings: List[str] = []
    team_map = _fetch_mlb_teams()

    chosen_season = seen_s[0]
    bat_splits: List[Dict[str, Any]] = []
    pit_splits: List[Dict[str, Any]] = []
    for yr in seen_s:
        try:
            b = _fetch_mlb_season_splits(yr, "hitting")
            p = _fetch_mlb_season_splits(yr, "pitching")
            if b or p:
                chosen_season = yr
                bat_splits = b
                pit_splits = p
                break
        except Exception as exc:
            warnings.append(f"MLB API {yr}: {exc}")

    if not bat_splits and not pit_splits:
        raise ValueError("Unable to retrieve MLB season stats from statsapi.mlb.com.")

    bios = _fetch_mlb_bios(chosen_season)
    savant_cur = _fetch_savant_bundle(chosen_season, warnings, include_full=True)
    h2_bat = _fetch_mlb_h2_splits(chosen_season, "hitting")
    h2_pit = _fetch_mlb_h2_splits(chosen_season, "pitching")

    now_iso = datetime.now(timezone.utc).isoformat()
    cur_res = _ingest_season_stats(
        conn,
        season=chosen_season,
        bat_splits=bat_splits,
        pit_splits=pit_splits,
        bios=bios,
        team_map=team_map,
        savant=savant_cur,
        h2_bat=h2_bat,
        h2_pit=h2_pit,
        now_iso=now_iso,
    )
    conn.commit()

    # Best-effort prior-year sync for Year-over-Year (YoY) skill delta tracking
    prev_season_synced: Optional[int] = None
    prev_year = chosen_season - 1
    if prev_year >= 2015:
        try:
            prev_bat = _fetch_mlb_season_splits(prev_year, "hitting")
            prev_pit = _fetch_mlb_season_splits(prev_year, "pitching")
            if prev_bat or prev_pit:
                savant_prev = _fetch_savant_bundle(prev_year, warnings, include_full=False)
                _ingest_season_stats(
                    conn,
                    season=prev_year,
                    bat_splits=prev_bat,
                    pit_splits=prev_pit,
                    bios=bios,
                    team_map=team_map,
                    savant=savant_prev,
                    h2_bat={},
                    h2_pit={},
                    now_iso=now_iso,
                )
                conn.commit()
                prev_season_synced = prev_year
        except Exception as exc:
            warnings.append(f"Prior-year ({prev_year}) sync skipped: {exc}")

    # Update active season to matched MLB season so Consensus/Radar align cleanly
    conn.execute(
        "UPDATE baseball_league_settings SET active_season = ?, updated_at = ? WHERE id = 1",
        (chosen_season, now_iso),
    )

    target_proj_season = chosen_season + 1
    marcel_count = generate_statcast_marcel_projections(conn, chosen_season, target_proj_season)

    conn.execute(
        """
        INSERT INTO baseball_imports (source_type, system_name, season, player_type, row_count, status, notes, created_at)
        VALUES ('mlb_statcast_sync', 'MLB + Statcast', ?, 'all', ?, ?, ?, ?)
        """,
        (
            chosen_season,
            cur_res["batters_synced"] + cur_res["pitchers_synced"],
            "partial" if warnings else "ok",
            f"Batters={cur_res['batters_synced']}, Pitchers={cur_res['pitchers_synced']}, "
            f"BatTrack={cur_res['bat_tracking_matched']}, Sprint={cur_res['sprint_speed_matched']}, "
            f"2H={cur_res['h2_splits_matched']}, Marcel={marcel_count}"
            + (f" | Warnings: {'; '.join(warnings[:2])}" if warnings else ""),
            now_iso,
        ),
    )
    conn.commit()

    roster_res = _sync_rosters_best_effort(conn, warnings)

    return {
        "season": chosen_season,
        "prev_season_synced": prev_season_synced,
        "target_projection_season": target_proj_season,
        "batters_synced": cur_res["batters_synced"],
        "pitchers_synced": cur_res["pitchers_synced"],
        "statcast_batters_matched": cur_res["statcast_batters_matched"],
        "statcast_pitchers_matched": cur_res["statcast_pitchers_matched"],
        "bat_tracking_matched": cur_res["bat_tracking_matched"],
        "sprint_speed_matched": cur_res["sprint_speed_matched"],
        "h2_splits_matched": cur_res["h2_splits_matched"],
        "marcel_projections_created": marcel_count,
        "rosters_synced": roster_res["rosters_synced"],
        "il_players_synced": roster_res["il_players_synced"],
        "warnings": warnings,
    }


def _fetch_mlb_spring_splits(season: int, group: str, timeout: int = 15) -> List[Dict[str, Any]]:
    url = (
        f"https://statsapi.mlb.com/api/v1/stats"
        f"?stats=season&group={group}&gameType=S&season={season}&playerPool=ALL&limit=1500&sportId=1"
    )
    resp = requests.get(url, headers=_HEADERS, timeout=timeout)
    resp.raise_for_status()
    stats_blocks = resp.json().get("stats") or []
    if not stats_blocks:
        return []
    return stats_blocks[0].get("splits") or []


def sync_spring_training_stats(conn: sqlite3.Connection, season: Optional[int] = None) -> Dict[str, Any]:
    """Pull Spring Training stats (gameType=S) from statsapi.mlb.com."""
    settings = get_league_settings(conn)
    act_yr = int(settings.get("active_season") or 2026)
    candidates = [int(season)] if season else [act_yr + 1, act_yr, 2026, 2025]
    seen_yrs: List[int] = []
    for y in candidates:
        if y not in seen_yrs:
            seen_yrs.append(y)

    warnings: List[str] = []
    team_map = _fetch_mlb_teams()
    chosen_yr = seen_yrs[0]
    bat_splits: List[Dict[str, Any]] = []
    pit_splits: List[Dict[str, Any]] = []

    for yr in seen_yrs:
        try:
            b = _fetch_mlb_spring_splits(yr, "hitting")
            p = _fetch_mlb_spring_splits(yr, "pitching")
            if b or p:
                chosen_yr = yr
                bat_splits = b
                pit_splits = p
                break
        except Exception as exc:
            warnings.append(f"Spring {yr}: {exc}")

    if not bat_splits and not pit_splits:
        raise ValueError("Unable to retrieve MLB Spring Training stats from statsapi.mlb.com.")

    now_iso = datetime.now(timezone.utc).isoformat()
    bat_count = 0
    pit_count = 0

    for sp in bat_splits:
        player_obj = sp.get("player") or {}
        st = sp.get("stat") or {}
        name = str(player_obj.get("fullName") or "").strip()
        if not name:
            continue
        pa = _to_int(st.get("plateAppearances") or st.get("atBats"))
        if pa < 1:
            continue
        mlbam_id = player_obj.get("id")
        team_id = (sp.get("team") or {}).get("id")
        team = team_map.get(int(team_id), "") if team_id else ""
        pos_raw = ((sp.get("position") or {}).get("abbreviation") or "UTIL").upper()
        if pos_raw in ("LF", "CF", "RF"):
            pos_raw = "OF"
        pid = _upsert_player(
            conn,
            mlbam_id=int(mlbam_id) if mlbam_id else None,
            name=name,
            team=team,
            positions=pos_raw,
            primary_pos=pos_raw,
            player_type="batter",
            age=None,
            bats="",
            throws="",
            now_iso=now_iso,
        )
        conn.execute(
            """
            INSERT INTO baseball_spring_stats (
                player_id, season, player_type, g, pa, ab, hr, r, rbi, sb, avg, ops, updated_at
            ) VALUES (?, ?, 'batter', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(player_id, season, player_type) DO UPDATE SET
                g = excluded.g, pa = excluded.pa, ab = excluded.ab, hr = excluded.hr,
                r = excluded.r, rbi = excluded.rbi, sb = excluded.sb,
                avg = excluded.avg, ops = excluded.ops, updated_at = excluded.updated_at
            """,
            (
                pid,
                chosen_yr,
                _to_int(st.get("gamesPlayed")),
                pa,
                _to_int(st.get("atBats")),
                _to_float(st.get("homeRuns")) or 0.0,
                _to_float(st.get("runs")) or 0.0,
                _to_float(st.get("rbi")) or 0.0,
                _to_float(st.get("stolenBases")) or 0.0,
                _to_float(st.get("avg")),
                _to_float(st.get("ops")),
                now_iso,
            ),
        )
        bat_count += 1

    for sp in pit_splits:
        player_obj = sp.get("player") or {}
        st = sp.get("stat") or {}
        name = str(player_obj.get("fullName") or "").strip()
        if not name:
            continue
        ip = parse_baseball_ip(st.get("inningsPitched"))
        if ip < 0.1:
            continue
        mlbam_id = player_obj.get("id")
        team_id = (sp.get("team") or {}).get("id")
        team = team_map.get(int(team_id), "") if team_id else ""
        gs = _to_int(st.get("gamesStarted"))
        pos_tag = "SP" if gs >= 1 else "RP"
        pid = _upsert_player(
            conn,
            mlbam_id=int(mlbam_id) if mlbam_id else None,
            name=name,
            team=team,
            positions=pos_tag,
            primary_pos=pos_tag,
            player_type="pitcher",
            age=None,
            bats="",
            throws="",
            now_iso=now_iso,
        )
        conn.execute(
            """
            INSERT INTO baseball_spring_stats (
                player_id, season, player_type, g, ip, k, bb, era, whip, updated_at
            ) VALUES (?, ?, 'pitcher', ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(player_id, season, player_type) DO UPDATE SET
                g = excluded.g, ip = excluded.ip, k = excluded.k, bb = excluded.bb,
                era = excluded.era, whip = excluded.whip, updated_at = excluded.updated_at
            """,
            (
                pid,
                chosen_yr,
                _to_int(st.get("gamesPlayed")),
                round(ip, 2),
                _to_float(st.get("strikeOuts")) or 0.0,
                _to_float(st.get("baseOnBalls")) or 0.0,
                _to_float(st.get("era")),
                _to_float(st.get("whip")),
                now_iso,
            ),
        )
        pit_count += 1

    conn.execute(
        """
        INSERT INTO baseball_imports (source_type, system_name, season, player_type, row_count, status, notes, created_at)
        VALUES ('mlb_spring_sync', 'MLB Spring Training', ?, 'all', ?, ?, ?, ?)
        """,
        (
            chosen_yr,
            bat_count + pit_count,
            "partial" if warnings else "ok",
            f"Batters={bat_count}, Pitchers={pit_count}",
            now_iso,
        ),
    )
    conn.commit()
    return {
        "season": chosen_yr,
        "batters_synced": bat_count,
        "pitchers_synced": pit_count,
        "synced_at": now_iso,
        "warnings": warnings,
    }
