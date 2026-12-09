import csv
from datetime import datetime, timezone
import io
import sqlite3
from typing import Any, Dict, List, Optional

from .mlb_sync import normalize_player_name
from .schema import get_league_settings, save_league_settings


def _clean_key(k: str) -> str:
    return str(k or "").strip().lower()


def _parse_num(val: Any) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s in ("--", "-", "N/A", "nan", "NaN", "inf", "-inf"):
        return None
    s = s.replace(",", "")
    if s.endswith("%"):
        s = s[:-1].strip()
    try:
        return float(s)
    except ValueError:
        return None


def _parse_pct(val: Any) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s in ("--", "-", "N/A"):
        return None
    had_pct = s.endswith("%")
    num = _parse_num(s)
    if num is None:
        return None
    # FanGraphs JSON/CSV sometimes stores percentages as 0.124 instead of 12.4
    if not had_pct and -1.0 < num < 1.0 and num != 0.0:
        return round(num * 100.0, 2)
    return round(num, 2)


def _canonical_display_name(raw_name: str) -> str:
    s = str(raw_name or "").strip()
    if "," in s and s.count(",") == 1:
        last, first = [part.strip() for part in s.split(",", 1)]
        if first and last:
            return f"{first} {last}"
    return s


def _get(row: Dict[str, str], *aliases: str) -> Optional[str]:
    for a in aliases:
        val = row.get(a.lower())
        if val is not None and str(val).strip() != "":
            return str(val).strip()
    return None


def _detect_player_type(headers_lower: set[str], first_rows: List[Dict[str, str]]) -> str:
    pitcher_cols = {"ip", "era", "whip", "fip", "xfip", "sv", "qs", "k/9", "bb/9", "siera", "stuff+"}
    batter_cols = {"pa", "ab", "rbi", "sb", "obp", "slg", "ops", "woba", "wrc+", "iso"}
    p_hits = len(headers_lower & pitcher_cols)
    b_hits = len(headers_lower & batter_cols)
    if p_hits > b_hits:
        return "pitcher"
    if b_hits > p_hits:
        return "batter"
    for r in first_rows[:10]:
        pos = (_get(r, "pos", "positions", "position", "position(s)", "elig") or "").upper()
        if "SP" in pos or "RP" in pos or pos == "P":
            return "pitcher"
    return "batter"


def _normalize_positions(raw_pos: str, player_type: str, gs: Optional[float], sv: Optional[float]) -> tuple[str, str]:
    cleaned = [p.strip().upper() for p in str(raw_pos or "").replace(",", "/").split("/") if p.strip()]
    normalized: List[str] = []
    for p in cleaned:
        if p in ("LF", "CF", "RF"):
            p = "OF"
        elif p == "UT":
            p = "UTIL"
        if p not in normalized:
            normalized.append(p)
    if not normalized:
        if player_type == "pitcher":
            p = "SP" if ((gs or 0) >= 5 or (sv or 0) < 3) else "RP"
            normalized = [p]
        else:
            normalized = ["UTIL"]
    return "/".join(normalized), normalized[0]


def import_fangraphs_csv(
    conn: sqlite3.Connection,
    *,
    csv_bytes: bytes,
    filename: str,
    system_name: str,
    season: int,
    import_kind: str = "projection",
    player_type_override: Optional[str] = None,
) -> Dict[str, Any]:
    text = csv_bytes.decode("utf-8-sig", errors="replace")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise ValueError("Uploaded file is empty.")
    first_line = lines[0]
    delimiter = "\t" if "\t" in first_line and ("," not in first_line or first_line.count("\t") >= first_line.count(",")) else ","

    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        raise ValueError("CSV file has no header row.")

    rows: List[Dict[str, str]] = []
    headers_lower: set[str] = {_clean_key(h) for h in reader.fieldnames if h}
    for raw in reader:
        norm = {_clean_key(k): (v or "").strip() for k, v in raw.items() if k is not None}
        if _get(norm, "name", "playername", "player", "player name"):
            rows.append(norm)

    if not rows:
        raise ValueError("File contains no player rows (expected a 'Name', 'Player', or 'PlayerName' column).")

    is_adp_import = import_kind in ("adp", "nfbc_adp")
    default_player_type = (
        player_type_override.lower().strip()
        if player_type_override and player_type_override.lower().strip() in ("batter", "pitcher")
        else _detect_player_type(headers_lower, rows)
    )

    clean_system = (system_name or "").strip() or ("NFBC ADP" if import_kind == "nfbc_adp" else Path_stem(filename))
    now_iso = datetime.now(timezone.utc).isoformat()
    warnings: List[str] = []

    matched_existing = 0
    created_players = 0
    imported_rows = 0
    seen_types: set[str] = set()

    for row in rows:
        raw_name = _get(row, "name", "playername", "player", "player name")
        if not raw_name:
            continue
        name = _canonical_display_name(raw_name)
        name_norm = normalize_player_name(name)
        fg_id = _get(row, "playerid", "fangraphs_id", "fg_id")
        mlbam_raw = _parse_num(_get(row, "mlbamid", "mlbam_id", "player_id"))
        mlbam_id = int(mlbam_raw) if mlbam_raw and mlbam_raw > 0 else None
        team = (_get(row, "team", "tm", "mlb") or "").upper()
        age_raw = _parse_num(_get(row, "age"))
        age = int(age_raw) if age_raw and age_raw > 0 else None
        adp = _parse_num(_get(row, "adp", "avg pick", "average pick"))
        if adp is not None and (adp <= 0 or adp >= 900):
            adp = None
        adp_min = _parse_num(_get(row, "min pick", "min", "min_pick"))
        if adp_min is not None and (adp_min <= 0 or adp_min >= 900):
            adp_min = None
        adp_max = _parse_num(_get(row, "max pick", "max", "max_pick"))
        if adp_max is not None and (adp_max <= 0 or adp_max >= 900):
            adp_max = None

        raw_pos_in_csv = _get(row, "pos", "positions", "position", "position(s)", "elig")
        if is_adp_import and not (player_type_override and player_type_override.lower().strip() in ("batter", "pitcher")):
            pos_tokens = {
                tok.strip().upper()
                for tok in str(raw_pos_in_csv or "").replace(",", "/").split("/")
                if tok.strip()
            }
            player_type = "pitcher" if (pos_tokens & {"P", "SP", "RP"}) else "batter"
        else:
            player_type = default_player_type
        seen_types.add(player_type)

        gs = _parse_num(_get(row, "gs"))
        sv = _parse_num(_get(row, "sv"))
        pos_str, primary_pos = _normalize_positions(raw_pos_in_csv or "", player_type, gs, sv)

        existing = None
        if mlbam_id is not None:
            existing = conn.execute("SELECT * FROM baseball_players WHERE mlbam_id = ?", (mlbam_id,)).fetchone()
        if existing is None and fg_id:
            existing = conn.execute("SELECT * FROM baseball_players WHERE fangraphs_id = ?", (fg_id,)).fetchone()
        if existing is None:
            existing = conn.execute(
                "SELECT * FROM baseball_players WHERE name_norm = ? AND player_type = ?",
                (name_norm, player_type),
            ).fetchone()
        if existing is None and is_adp_import:
            existing = conn.execute(
                "SELECT * FROM baseball_players WHERE name_norm = ?",
                (name_norm,),
            ).fetchone()

        if existing is not None:
            matched_existing += 1
            player_id = int(existing["id"])
            safe_mlbam_id = mlbam_id
            if safe_mlbam_id is not None and existing["mlbam_id"] is None:
                conflict = conn.execute(
                    "SELECT 1 FROM baseball_players WHERE mlbam_id = ? AND id != ?",
                    (safe_mlbam_id, player_id),
                ).fetchone()
                if conflict is not None:
                    safe_mlbam_id = None
            safe_fg_id = fg_id
            if safe_fg_id and existing["fangraphs_id"] is None:
                conflict = conn.execute(
                    "SELECT 1 FROM baseball_players WHERE fangraphs_id = ? AND id != ?",
                    (safe_fg_id, player_id),
                ).fetchone()
                if conflict is not None:
                    safe_fg_id = None
            conn.execute(
                """
                UPDATE baseball_players
                SET mlbam_id = COALESCE(mlbam_id, ?),
                    fangraphs_id = COALESCE(fangraphs_id, ?),
                    team = CASE WHEN ? != '' THEN ? ELSE team END,
                    positions = CASE WHEN ? != '' AND ? != 'P' THEN ? ELSE positions END,
                    primary_pos = CASE WHEN ? != '' AND ? != 'P' THEN ? ELSE primary_pos END,
                    age = COALESCE(?, age),
                    adp = COALESCE(?, adp),
                    adp_min = COALESCE(?, adp_min),
                    adp_max = COALESCE(?, adp_max),
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    safe_mlbam_id,
                    safe_fg_id,
                    team,
                    team,
                    raw_pos_in_csv or "",
                    pos_str,
                    pos_str,
                    raw_pos_in_csv or "",
                    primary_pos,
                    primary_pos,
                    age,
                    adp,
                    adp_min,
                    adp_max,
                    now_iso,
                    player_id,
                ),
            )
        else:
            created_players += 1
            cur = conn.execute(
                """
                INSERT INTO baseball_players (
                    mlbam_id, fangraphs_id, name, name_norm, team, positions, primary_pos,
                    player_type, age, adp, adp_min, adp_max, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mlbam_id,
                    fg_id,
                    name,
                    name_norm,
                    team,
                    pos_str,
                    primary_pos,
                    player_type,
                    age,
                    adp,
                    adp_min,
                    adp_max,
                    now_iso,
                ),
            )
            player_id = int(cur.lastrowid)

        if adp is not None:
            snap_date = now_iso[:10]
            conn.execute(
                """
                INSERT OR REPLACE INTO baseball_adp_history (
                    player_id, snapshot_date, source_name, adp, adp_min, adp_max
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (player_id, snap_date, clean_system, adp, adp_min, adp_max),
            )

        if is_adp_import:
            imported_rows += 1
            continue

        if import_kind == "leaderboard":
            if player_type == "batter":
                wrc_plus = _parse_num(_get(row, "wrc+"))
                woba = _parse_num(_get(row, "woba"))
                war = _parse_num(_get(row, "war", "fwar"))
                xba = _parse_num(_get(row, "xba", "est_ba"))
                xslg = _parse_num(_get(row, "xslg", "est_slg"))
                xwoba = _parse_num(_get(row, "xwoba", "est_woba"))
                barrel_pct = _parse_pct(_get(row, "barrel%", "brl%"))
                hard_hit_pct = _parse_pct(_get(row, "hardhit%", "hardhit"))
                avg_ev = _parse_num(_get(row, "ev", "avg_ev"))
                babip = _parse_num(_get(row, "babip"))
                iso = _parse_num(_get(row, "iso"))
                conn.execute(
                    """
                    INSERT INTO baseball_season_stats (
                        player_id, season, player_type, woba, wrc_plus, war, babip, iso,
                        xba, xslg, xwoba, barrel_pct, hard_hit_pct, avg_ev, updated_at
                    ) VALUES (?, ?, 'batter', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(player_id, season, player_type) DO UPDATE SET
                        woba = COALESCE(excluded.woba, baseball_season_stats.woba),
                        wrc_plus = COALESCE(excluded.wrc_plus, baseball_season_stats.wrc_plus),
                        war = COALESCE(excluded.war, baseball_season_stats.war),
                        babip = COALESCE(excluded.babip, baseball_season_stats.babip),
                        iso = COALESCE(excluded.iso, baseball_season_stats.iso),
                        xba = COALESCE(excluded.xba, baseball_season_stats.xba),
                        xslg = COALESCE(excluded.xslg, baseball_season_stats.xslg),
                        xwoba = COALESCE(excluded.xwoba, baseball_season_stats.xwoba),
                        barrel_pct = COALESCE(excluded.barrel_pct, baseball_season_stats.barrel_pct),
                        hard_hit_pct = COALESCE(excluded.hard_hit_pct, baseball_season_stats.hard_hit_pct),
                        avg_ev = COALESCE(excluded.avg_ev, baseball_season_stats.avg_ev),
                        updated_at = excluded.updated_at
                    """,
                    (
                        player_id,
                        season,
                        woba,
                        wrc_plus,
                        war,
                        babip,
                        iso,
                        xba,
                        xslg,
                        xwoba,
                        barrel_pct,
                        hard_hit_pct,
                        avg_ev,
                        now_iso,
                    ),
                )
            else:
                fip = _parse_num(_get(row, "fip"))
                xfip = _parse_num(_get(row, "xfip"))
                siera = _parse_num(_get(row, "siera"))
                war = _parse_num(_get(row, "war", "fwar"))
                xera = _parse_num(_get(row, "xera"))
                k_bb_pct = _parse_pct(_get(row, "k-bb%"))
                csw_pct = _parse_pct(_get(row, "csw%"))
                stuff_plus = _parse_num(_get(row, "stuff+"))
                barrel_pct = _parse_pct(_get(row, "barrel%", "brl%"))
                hard_hit_pct = _parse_pct(_get(row, "hardhit%"))
                qs_val = _parse_num(_get(row, "qs"))
                hld_val = _parse_num(_get(row, "hld", "hd"))
                conn.execute(
                    """
                    INSERT INTO baseball_season_stats (
                        player_id, season, player_type, fip, xfip, siera, war, xera,
                        k_bb_pct, csw_pct, stuff_plus, barrel_pct, hard_hit_pct,
                        qs, hld, updated_at
                    ) VALUES (?, ?, 'pitcher', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(player_id, season, player_type) DO UPDATE SET
                        fip = COALESCE(excluded.fip, baseball_season_stats.fip),
                        xfip = COALESCE(excluded.xfip, baseball_season_stats.xfip),
                        siera = COALESCE(excluded.siera, baseball_season_stats.siera),
                        war = COALESCE(excluded.war, baseball_season_stats.war),
                        xera = COALESCE(excluded.xera, baseball_season_stats.xera),
                        k_bb_pct = COALESCE(excluded.k_bb_pct, baseball_season_stats.k_bb_pct),
                        csw_pct = COALESCE(excluded.csw_pct, baseball_season_stats.csw_pct),
                        stuff_plus = COALESCE(excluded.stuff_plus, baseball_season_stats.stuff_plus),
                        barrel_pct = COALESCE(excluded.barrel_pct, baseball_season_stats.barrel_pct),
                        hard_hit_pct = COALESCE(excluded.hard_hit_pct, baseball_season_stats.hard_hit_pct),
                        qs = COALESCE(excluded.qs, baseball_season_stats.qs),
                        hld = COALESCE(excluded.hld, baseball_season_stats.hld),
                        updated_at = excluded.updated_at
                    """,
                    (
                        player_id,
                        season,
                        fip,
                        xfip,
                        siera,
                        war,
                        xera,
                        k_bb_pct,
                        csw_pct,
                        stuff_plus,
                        barrel_pct,
                        hard_hit_pct,
                        qs_val,
                        hld_val,
                        now_iso,
                    ),
                )
            imported_rows += 1
            continue

        # Projection import
        if player_type == "batter":
            g = _parse_num(_get(row, "g")) or 0.0
            pa = _parse_num(_get(row, "pa")) or 0.0
            ab = _parse_num(_get(row, "ab")) or (round(pa * 0.89, 1) if pa > 0 else 0.0)
            avg = _parse_num(_get(row, "avg", "ba"))
            obp = _parse_num(_get(row, "obp"))
            slg = _parse_num(_get(row, "slg"))
            ops = _parse_num(_get(row, "ops"))
            if ops is None and obp is not None and slg is not None:
                ops = round(obp + slg, 3)
            h = _parse_num(_get(row, "h"))
            if h is None and ab > 0 and avg is not None:
                h = round(ab * avg, 1)
            r = _parse_num(_get(row, "r")) or 0.0
            hr = _parse_num(_get(row, "hr")) or 0.0
            rbi = _parse_num(_get(row, "rbi")) or 0.0
            sb = _parse_num(_get(row, "sb")) or 0.0
            woba = _parse_num(_get(row, "woba"))
            wrc_plus = _parse_num(_get(row, "wrc+"))
            war = _parse_num(_get(row, "war", "fwar"))

            conn.execute(
                """
                INSERT INTO baseball_projections (
                    player_id, system_name, season, player_type,
                    g, pa, ab, r, h, hr, rbi, sb, avg, obp, slg, ops, woba, wrc_plus, war, adp, updated_at
                ) VALUES (?, ?, ?, 'batter', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(player_id, system_name, season, player_type) DO UPDATE SET
                    g = excluded.g, pa = excluded.pa, ab = excluded.ab,
                    r = excluded.r, h = excluded.h, hr = excluded.hr,
                    rbi = excluded.rbi, sb = excluded.sb,
                    avg = excluded.avg, obp = excluded.obp, slg = excluded.slg, ops = excluded.ops,
                    woba = excluded.woba, wrc_plus = excluded.wrc_plus, war = excluded.war,
                    adp = COALESCE(excluded.adp, baseball_projections.adp),
                    updated_at = excluded.updated_at
                """,
                (
                    player_id,
                    clean_system,
                    season,
                    g,
                    pa,
                    ab,
                    r,
                    h or 0.0,
                    hr,
                    rbi,
                    sb,
                    avg,
                    obp,
                    slg,
                    ops,
                    woba,
                    wrc_plus,
                    war,
                    adp,
                    now_iso,
                ),
            )
        else:
            ip = _parse_num(_get(row, "ip")) or 0.0
            gs_val = _parse_num(_get(row, "gs")) or 0.0
            w = _parse_num(_get(row, "w")) or 0.0
            qs = _parse_num(_get(row, "qs"))
            if qs is None and gs_val >= 5 and ip > 0:
                era_tmp = _parse_num(_get(row, "era")) or 4.10
                qs = round(gs_val * max(0.20, min(0.78, 0.55 - (era_tmp - 3.80) * 0.12)), 1)
            sv_val = sv or 0.0
            hld = _parse_num(_get(row, "hld", "hd")) or 0.0
            era = _parse_num(_get(row, "era"))
            whip = _parse_num(_get(row, "whip"))
            k = _parse_num(_get(row, "so", "k")) or 0.0
            er = _parse_num(_get(row, "er"))
            if er is None and era is not None and ip > 0:
                er = round(era * ip / 9.0, 1)
            bb_allowed = _parse_num(_get(row, "bb"))
            ha = _parse_num(_get(row, "h"))
            if ha is None and bb_allowed is not None and whip is not None and ip > 0:
                ha = round(max(0.0, whip * ip - bb_allowed), 1)
            elif bb_allowed is None and ha is not None and whip is not None and ip > 0:
                bb_allowed = round(max(0.0, whip * ip - ha), 1)
            elif ha is None and bb_allowed is None and whip is not None and ip > 0:
                total_br = whip * ip
                bb_allowed = round(total_br * 0.27, 1)
                ha = round(total_br * 0.73, 1)

            k9 = _parse_num(_get(row, "k/9"))
            if k9 is None and ip > 0:
                k9 = round(k * 9.0 / ip, 2)
            fip = _parse_num(_get(row, "fip"))
            xfip = _parse_num(_get(row, "xfip"))
            war = _parse_num(_get(row, "war", "fwar"))
            k_bb_pct = _parse_pct(_get(row, "k-bb%"))

            conn.execute(
                """
                INSERT INTO baseball_projections (
                    player_id, system_name, season, player_type,
                    gs, ip, w, qs, sv, hld, er, hits_allowed, bb_allowed, k,
                    era, whip, k9, fip, xfip, war, k_bb_pct, adp, updated_at
                ) VALUES (?, ?, ?, 'pitcher', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(player_id, system_name, season, player_type) DO UPDATE SET
                    gs = excluded.gs, ip = excluded.ip, w = excluded.w, qs = excluded.qs,
                    sv = excluded.sv, hld = excluded.hld, er = excluded.er,
                    hits_allowed = excluded.hits_allowed, bb_allowed = excluded.bb_allowed,
                    k = excluded.k, era = excluded.era, whip = excluded.whip,
                    k9 = excluded.k9, fip = excluded.fip, xfip = excluded.xfip,
                    war = excluded.war, k_bb_pct = excluded.k_bb_pct,
                    adp = COALESCE(excluded.adp, baseball_projections.adp),
                    updated_at = excluded.updated_at
                """,
                (
                    player_id,
                    clean_system,
                    season,
                    gs_val,
                    ip,
                    w,
                    qs or 0.0,
                    sv_val,
                    hld,
                    er or 0.0,
                    ha or 0.0,
                    bb_allowed or 0.0,
                    k,
                    era,
                    whip,
                    k9,
                    fip,
                    xfip,
                    war,
                    k_bb_pct,
                    adp,
                    now_iso,
                ),
            )

        imported_rows += 1

    # Register projection system into consensus_weights if not present yet
    if import_kind == "projection" and imported_rows > 0:
        cfg = get_league_settings(conn)
        weights = dict(cfg.get("consensus_weights") or {})
        changed = False
        if clean_system != "Statcast-Marcel" and "Statcast-Marcel" in weights:
            other_real = [k for k in weights if k not in ("Statcast-Marcel", clean_system)]
            if not other_real and float(weights.get("Statcast-Marcel") or 0) > 0:
                weights["Statcast-Marcel"] = 0.0
                changed = True
        if clean_system not in weights:
            weights[clean_system] = 1.0
            changed = True
        if changed:
            save_league_settings(conn, {"consensus_weights": weights})

    summary_type = "all" if len(seen_types) > 1 else (next(iter(seen_types)) if seen_types else default_player_type)
    conn.execute(
        """
        INSERT INTO baseball_imports (source_type, system_name, season, player_type, row_count, status, notes, created_at)
        VALUES (?, ?, ?, ?, ?, 'ok', ?, ?)
        """,
        (
            "nfbc_adp" if import_kind == "nfbc_adp" else "fangraphs_csv",
            clean_system,
            season,
            summary_type,
            imported_rows,
            f"kind={import_kind}, file={filename}, matched={matched_existing}, created={created_players}",
            now_iso,
        ),
    )
    conn.commit()

    return {
        "system_name": clean_system,
        "season": season,
        "import_kind": import_kind,
        "player_type": summary_type,
        "imported_rows": imported_rows,
        "matched_existing": matched_existing,
        "created_players": created_players,
        "warnings": warnings,
    }


def Path_stem(filename: str) -> str:
    base = (filename or "Custom").rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    return base.rsplit(".", 1)[0] or "Custom"
