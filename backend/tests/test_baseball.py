from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.baseball import media, mlb_sync, rosters
from app.apps.baseball.valuation import slot_for_overall_pick, snake_pick_for_slot
from app.core import database


@pytest.fixture
def baseball_client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_baseball.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db(db_file)
    return TestClient(main.app)


SAMPLE_BATTERS_ATC = """Name,Team,POS,PA,AB,H,HR,R,RBI,SB,AVG,OBP,SLG,wOBA,wRC+,WAR,ADP,PlayerId,MLBAMID
Aaron Judge,NYY,OF,670,550,175,52,125,130,8,.318,.445,.660,.455,205,9.5,2.1,15640,592450
Shohei Ohtani,LAD,DH,690,590,180,48,132,120,38,.305,.405,.620,.428,188,8.8,1.2,19755,660271
Bobby Witt Jr.,KC,SS,685,620,192,32,118,104,35,.310,.368,.555,.392,158,8.4,3.0,25764,677951
Julio Rodriguez,SEA,OF,650,595,165,28,94,92,26,.277,.335,.478,.350,128,4.9,18.5,23697,677594
Cal Raleigh,SEA,C,580,505,118,34,76,94,4,.234,.315,.465,.335,121,4.6,55.0,21534,663728
"""

SAMPLE_BATTERS_THEBATX = """Name,Team,POS,PA,AB,H,HR,R,RBI,SB,AVG,OBP,SLG,ADP,PlayerId,MLBAMID
Aaron Judge,NYY,OF,655,540,165,46,118,120,7,.306,.430,.630,2.1,15640,592450
Shohei Ohtani,LAD,DH,680,585,175,45,126,115,34,.299,.398,.598,1.2,19755,660271
Bobby Witt Jr.,KC,SS,680,615,188,30,115,100,33,.306,.362,.540,3.0,25764,677951
Julio Rodriguez,SEA,OF,645,590,170,33,101,102,31,.288,.348,.510,18.5,23697,677594
Cal Raleigh,SEA,C,570,498,116,32,74,90,3,.233,.312,.455,55.0,21534,663728
"""

SAMPLE_PITCHERS_ATC = """Name,Team,POS,GS,IP,W,QS,SV,HLD,SO,BB,H,ER,ERA,WHIP,K/9,FIP,WAR,ADP,PlayerId,MLBAMID
Tarik Skubal,DET,SP,31,195.0,16,22,0,0,235,38,142,58,2.68,0.92,10.85,2.75,6.1,12.0,22267,669373
Paul Skenes,PIT,SP,30,186.0,14,20,0,0,228,44,136,56,2.71,0.97,11.03,2.80,5.6,14.5,33677,694973
Emmanuel Clase,CLE,RP,0,70.0,4,0,42,0,72,14,48,16,2.06,0.89,9.26,2.35,2.4,34.0,21032,661403
Logan Gilbert,SEA,SP,32,200.0,13,21,0,0,215,36,154,70,3.15,0.95,9.68,3.20,4.5,28.0,22250,669302
"""

SAMPLE_STATCAST_LEADERBOARD = """Name,Team,wOBA,wRC+,xwOBA,xBA,xSLG,Barrel%,HardHit%,PlayerId,MLBAMID
Julio Rodriguez,SEA,.325,108,.368,.288,.512,13.4%,49.2%,23697,677594
Cal Raleigh,SEA,.345,124,.305,.215,.405,4.1%,36.0%,21534,663728
"""

SAMPLE_NFBC_ADP_TSV = (
    "Rank\tPlayer\tTeam\tPos\tADP\tMin Pick\tMax Pick\n"
    "1\t\"Ohtani, Shohei\"\tLAD\tUT\t1.1\t1\t3\n"
    "2\t\"Witt Jr., Bobby\"\tKC\tSS\t2.2\t1\t4\n"
    "3\t\"Skubal, Tarik\"\tDET\tP\t9.4\t6\t14\n"
)


def test_league_settings_nfbc_default_and_presets(baseball_client):
    r0 = baseball_client.get("/api/baseball/settings")
    assert r0.status_code == 200
    s0 = r0.json()
    assert s0["num_teams"] == 15
    assert s0["draft_type"] == "snake"
    assert s0["draft_rounds"] == 50
    assert s0["bench_slots"] == 27
    assert s0["min_ip"] == 950
    assert s0["roster_slots"]["P"] == 9
    assert s0["roster_slots"]["C"] == 2
    assert s0["hitting_categories"] == ["R", "HR", "RBI", "SB", "AVG"]

    # Switch to 12-team 6x6 preset
    r1 = baseball_client.post("/api/baseball/settings/preset", json={"preset_id": "12_6x6"})
    assert r1.status_code == 200
    s1 = r1.json()
    assert "OBP" in s1["hitting_categories"]
    assert "QS" in s1["pitching_categories"]
    assert s1["draft_type"] == "auction"

    # Switch back to NFBC Draft Champions preset
    r2 = baseball_client.post("/api/baseball/settings/preset", json={"preset_id": "nfbc_dc"})
    assert r2.status_code == 200
    assert r2.json()["draft_rounds"] == 50
    assert r2.json()["num_teams"] == 15


def test_snake_math():
    assert snake_pick_for_slot(1, 1, 15) == 1
    assert snake_pick_for_slot(1, 15, 15) == 15
    assert snake_pick_for_slot(2, 15, 15) == 16
    assert snake_pick_for_slot(2, 1, 15) == 30
    assert snake_pick_for_slot(50, 1, 15) == 750
    assert slot_for_overall_pick(16, 15) == (2, 15)
    assert slot_for_overall_pick(30, 15) == (2, 1)


def test_fangraphs_nfbc_adp_snake_clock_undo_and_radar(baseball_client):
    # 1. Import ATC Batters + Pitchers
    r_bat1 = baseball_client.post(
        "/api/baseball/import/fangraphs",
        files={"file": ("atc_batters.csv", SAMPLE_BATTERS_ATC.encode("utf-8"), "text/csv")},
        data={"system_name": "ATC", "season": "2027", "import_kind": "projection"},
    )
    assert r_bat1.status_code == 200, r_bat1.text
    assert r_bat1.json()["imported_rows"] == 5

    r_pit1 = baseball_client.post(
        "/api/baseball/import/fangraphs",
        files={"file": ("atc_pitchers.csv", SAMPLE_PITCHERS_ATC.encode("utf-8"), "text/csv")},
        data={"system_name": "ATC", "season": "2027", "import_kind": "projection"},
    )
    assert r_pit1.status_code == 200, r_pit1.text
    assert r_pit1.json()["imported_rows"] == 4

    # 2. Import THE BAT X + NFBC ADP TSV ("Last, First" format)
    r_bat2 = baseball_client.post(
        "/api/baseball/import/fangraphs",
        files={"file": ("thebatx_batters.csv", SAMPLE_BATTERS_THEBATX.encode("utf-8"), "text/csv")},
        data={"system_name": "THE BAT X", "season": "2027", "import_kind": "projection"},
    )
    assert r_bat2.status_code == 200
    assert r_bat2.json()["matched_existing"] == 5

    r_adp = baseball_client.post(
        "/api/baseball/import/fangraphs",
        files={"file": ("nfbc_adp.tsv", SAMPLE_NFBC_ADP_TSV.encode("utf-8"), "text/tab-separated-values")},
        data={"system_name": "NFBC ADP", "season": "2027", "import_kind": "nfbc_adp"},
    )
    assert r_adp.status_code == 200, r_adp.text
    assert r_adp.json()["imported_rows"] == 3
    assert r_adp.json()["matched_existing"] == 3

    # Verify adp_min and adp_max updated from NFBC TSV
    r_rater = baseball_client.get("/api/baseball/rater?source=consensus")
    assert r_rater.status_code == 200
    rater = r_rater.json()
    ohtani = next(p for p in rater["players"] if p["name"] == "Shohei Ohtani")
    skubal = next(p for p in rater["players"] if p["name"] == "Tarik Skubal")
    assert ohtani["adp"] == pytest.approx(1.1)
    assert ohtani["adp_min"] == pytest.approx(1.0)
    assert ohtani["adp_max"] == pytest.approx(3.0)

    # 3. Snake clock jump, draft pick logging, active vs bench, and undo
    r_clock = baseball_client.put("/api/baseball/draft/clock", json={"draft_slot": 3, "current_pick": 3})
    assert r_clock.status_code == 200
    board0 = r_clock.json()
    assert board0["draft_slot"] == 3
    assert board0["current_pick"] == 3
    assert board0["is_my_turn"] is True
    assert board0["active_capacity"] == 23
    assert board0["bench_capacity"] == 27
    assert board0["total_roster_spots"] == 50
    assert len(board0["my_picks_by_round"]) == 50
    assert board0["my_picks_by_round"][1]["scheduled_pick"] == 28  # Round 2, Slot 3 in 15-team snake

    # Draft Ohtani on my_team -> auto-advances current_pick to 4
    r_pick1 = baseball_client.put(
        f"/api/baseball/draft/{ohtani['player_id']}",
        json={"status": "my_team", "tag": "target"},
    )
    assert r_pick1.status_code == 200
    board1 = r_pick1.json()
    assert board1["current_pick"] == 4
    assert board1["active_filled"] == 1
    assert board1["hitter_count"] == 1
    assert len(board1["pick_log"]) == 1
    assert board1["pick_log"][0]["pick"] == 3

    # Draft Skubal as taken by another team -> auto-advances to 5 & updates active/log
    r_pick2 = baseball_client.put(
        f"/api/baseball/draft/{skubal['player_id']}",
        json={"status": "drafted"},
    )
    assert r_pick2.status_code == 200
    board2 = r_pick2.json()
    assert board2["current_pick"] == 5
    assert len(board2["pick_log"]) == 2

    # Undo reverts Skubal and rolls clock back to 4
    r_undo = baseball_client.post("/api/baseball/draft/undo")
    assert r_undo.status_code == 200
    board_undo = r_undo.json()
    assert board_undo["current_pick"] == 4
    assert len(board_undo["pick_log"]) == 1

    # Give Julio & Cal season stats and check Statcast radar
    conn = database.get_connection()
    try:
        jrod_id = conn.execute("SELECT id FROM baseball_players WHERE mlbam_id = 677594").fetchone()["id"]
        cal_id = conn.execute("SELECT id FROM baseball_players WHERE mlbam_id = 663728").fetchone()["id"]
        conn.execute(
            "INSERT INTO baseball_season_stats (player_id, season, player_type, pa, ab, hr, avg, ops, updated_at) VALUES (?, 2026, 'batter', 580, 520, 20, .258, .750, '2026-12-06T00:00:00Z')",
            (jrod_id,),
        )
        conn.execute(
            "INSERT INTO baseball_season_stats (player_id, season, player_type, pa, ab, hr, avg, ops, updated_at) VALUES (?, 2026, 'batter', 520, 455, 29, .240, .810, '2026-12-06T00:00:00Z')",
            (cal_id,),
        )
        conn.commit()
    finally:
        conn.close()

    r_lb = baseball_client.post(
        "/api/baseball/import/fangraphs",
        files={"file": ("fg_leaderboard.csv", SAMPLE_STATCAST_LEADERBOARD.encode("utf-8"), "text/csv")},
        data={"system_name": "FG Leaderboard", "season": "2026", "import_kind": "leaderboard"},
    )
    assert r_lb.status_code == 200

    r_radar = baseball_client.get("/api/baseball/radar?player_type=batter")
    assert r_radar.status_code == 200
    radar = r_radar.json()
    assert "Julio Rodriguez" in {p["name"] for p in radar["buy_low"]}
    assert "Cal Raleigh" in {p["name"] for p in radar["sell_high"]}

    # Reset draft board
    r_reset = baseball_client.post("/api/baseball/draft/reset?clear_tags=false")
    assert r_reset.status_code == 200
    assert r_reset.json()["current_pick"] == 1
    assert r_reset.json()["filled_spots"] == 0
    assert len(r_reset.json()["targets"]) == 1

    # 4. Scratch Pad: tag Julio Rodriguez as sleeper and Cal Raleigh as avoid, verify Statcast diffs + reorder
    jrod = next(p for p in rater["players"] if p["name"] == "Julio Rodriguez")
    cal = next(p for p in rater["players"] if p["name"] == "Cal Raleigh")

    r_tag1 = baseball_client.put(
        f"/api/baseball/draft/{jrod['player_id']}",
        json={"tag": "sleeper", "notes": "Great xwOBA bounce-back", "auto_advance": False},
    )
    assert r_tag1.status_code == 200
    r_tag2 = baseball_client.put(
        f"/api/baseball/draft/{cal['player_id']}",
        json={"tag": "avoid", "notes": "Low barrel%", "auto_advance": False},
    )
    assert r_tag2.status_code == 200

    r_pad = baseball_client.get("/api/baseball/scratchpad?source=consensus")
    assert r_pad.status_code == 200
    pad = r_pad.json()
    assert pad["total_tagged"] == 3  # Ohtani (target), Julio (sleeper), Cal (avoid)
    assert pad["counts_by_tag"]["target"] == 1
    assert pad["counts_by_tag"]["sleeper"] == 1
    assert pad["counts_by_tag"]["avoid"] == 1

    jrod_pad = next(p for p in pad["players"] if p["player_id"] == jrod["player_id"])
    assert jrod_pad["statcast"]["barrel_pct"] == pytest.approx(13.4)
    assert jrod_pad["statcast"]["xwoba_diff"] == pytest.approx(0.043)

    # Reorder so Julio Rodriguez is #1 priority ahead of Ohtani
    r_reord = baseball_client.put(
        "/api/baseball/scratchpad/reorder",
        json={"player_ids": [jrod["player_id"], ohtani["player_id"], cal["player_id"]]},
    )
    assert r_reord.status_code == 200
    reord_pad = r_reord.json()
    assert [p["player_id"] for p in reord_pad["players"]] == [
        jrod["player_id"],
        ohtani["player_id"],
        cal["player_id"],
    ]

    # Clear Cal's tag -> drops to 2 tagged players
    baseball_client.put(
        f"/api/baseball/draft/{cal['player_id']}",
        json={"tag": "", "auto_advance": False},
    )
    pad_after = baseball_client.get("/api/baseball/scratchpad").json()
    assert pad_after["total_tagged"] == 2


def test_mlb_statcast_sync_mocked(baseball_client, monkeypatch):
    monkeypatch.setattr(mlb_sync, "_fetch_mlb_teams", lambda timeout=15: {147: "NYY", 119: "LAD"})
    monkeypatch.setattr(
        mlb_sync,
        "_fetch_mlb_bios",
        lambda season, timeout=15: {
            592450: {"age": 34, "bats": "R", "throws": "R", "primary_pos": "OF"},
            669373: {"age": 29, "bats": "L", "throws": "L", "primary_pos": "SP"},
        },
    )

    def fake_splits(season, group, timeout=20):
        if season != 2026:
            return []
        if group == "hitting":
            return [
                {
                    "player": {"id": 592450, "fullName": "Aaron Judge"},
                    "team": {"id": 147},
                    "position": {"abbreviation": "CF"},
                    "stat": {
                        "gamesPlayed": 152,
                        "plateAppearances": 670,
                        "atBats": 545,
                        "runs": 122,
                        "hits": 175,
                        "homeRuns": 53,
                        "rbi": 136,
                        "stolenBases": 10,
                        "baseOnBalls": 115,
                        "strikeOuts": 158,
                        "avg": ".321",
                        "obp": ".454",
                        "slg": ".688",
                        "ops": "1.142",
                        "babip": ".350",
                    },
                }
            ]
        return [
            {
                "player": {"id": 669373, "fullName": "Tarik Skubal"},
                "team": {"id": 119},
                "stat": {
                    "gamesStarted": 31,
                    "inningsPitched": "192.1",
                    "wins": 17,
                    "losses": 4,
                    "saves": 0,
                    "holds": 0,
                    "earnedRuns": 52,
                    "hits": 140,
                    "baseOnBalls": 36,
                    "strikeOuts": 232,
                    "battersFaced": 745,
                    "era": "2.43",
                    "whip": "0.91",
                },
            }
        ]

    monkeypatch.setattr(mlb_sync, "_fetch_mlb_season_splits", fake_splits)
    monkeypatch.setattr(mlb_sync, "_fetch_mlb_h2_splits", lambda season, group, timeout=15: {})
    monkeypatch.setattr(
        mlb_sync,
        "_sync_rosters_best_effort",
        lambda conn, warnings: {"rosters_synced": 2, "il_players_synced": 0},
    )

    def fake_savant(url, timeout=20):
        if "type=batter" in url and "expected_statistics" in url:
            return {592450: {"est_ba": ".308", "est_slg": ".665", "est_woba": ".442", "woba": ".452"}}
        if "type=batter" in url:
            return {592450: {"brl_percent": "24.5", "ev95percent": "58.2", "avg_hit_speed": "96.1"}}
        if "type=pitcher" in url and "expected_statistics" in url:
            return {669373: {"xera": "2.58"}}
        return {669373: {"brl_percent": "4.8", "ev95percent": "31.2"}}

    monkeypatch.setattr(mlb_sync, "_fetch_savant_csv", fake_savant)

    r_sync = baseball_client.post("/api/baseball/sync/mlb", json={"season": 2026})
    assert r_sync.status_code == 200, r_sync.text
    body = r_sync.json()
    assert body["batters_synced"] == 1
    assert body["pitchers_synced"] == 1
    assert body["statcast_batters_matched"] == 1
    assert body["statcast_pitchers_matched"] == 1
    assert body["marcel_projections_created"] == 2

    r_rater = baseball_client.get("/api/baseball/rater?source=Statcast-Marcel")
    assert r_rater.status_code == 200
    assert {p["name"] for p in r_rater.json()["players"]} == {"Aaron Judge", "Tarik Skubal"}


def test_multi_draft_and_portfolio_exposure(baseball_client):
    baseball_client.post(
        "/api/baseball/import/fangraphs",
        files={"file": ("atc_batters.csv", SAMPLE_BATTERS_ATC.encode("utf-8"), "text/csv")},
        data={"system_name": "ATC", "season": "2027", "import_kind": "projection"},
    )
    baseball_client.post(
        "/api/baseball/import/fangraphs",
        files={"file": ("atc_pitchers.csv", SAMPLE_PITCHERS_ATC.encode("utf-8"), "text/csv")},
        data={"system_name": "ATC", "season": "2027", "import_kind": "projection"},
    )

    r_drafts0 = baseball_client.get("/api/baseball/drafts")
    assert r_drafts0.status_code == 200
    drafts0 = r_drafts0.json()
    assert len(drafts0) == 1
    d1_id = drafts0[0]["id"]

    # Create Draft #2 (slot 12, $150 entry fee)
    r_create = baseball_client.post(
        "/api/baseball/drafts",
        json={"name": "DC #2 - High Stakes", "draft_slot": 12, "entry_fee": 150.0},
    )
    assert r_create.status_code == 200, r_create.text
    d2 = r_create.json()
    d2_id = d2["id"]
    assert d2["draft_slot"] == 12
    assert d2["entry_fee"] == pytest.approx(150.0)

    rater = baseball_client.get(f"/api/baseball/rater?source=ATC&draft_id={d1_id}").json()
    ohtani = next(p for p in rater["players"] if p["name"] == "Shohei Ohtani")
    judge = next(p for p in rater["players"] if p["name"] == "Aaron Judge")
    skubal = next(p for p in rater["players"] if p["name"] == "Tarik Skubal")

    # Tag Ohtani globally -> visible in both drafts' Scratch Pad
    baseball_client.put(
        f"/api/baseball/draft/{ohtani['player_id']}?draft_id={d1_id}",
        json={"tag": "target", "notes": "1.01 lock", "auto_advance": False},
    )
    pad_d1 = baseball_client.get(f"/api/baseball/scratchpad?draft_id={d1_id}").json()
    pad_d2 = baseball_client.get(f"/api/baseball/scratchpad?draft_id={d2_id}").json()
    assert pad_d1["total_tagged"] == 1
    assert pad_d2["total_tagged"] == 1

    # Draft #1 picks: Ohtani on my_team (#1), Judge drafted by other (#2)
    baseball_client.put(
        f"/api/baseball/draft/{ohtani['player_id']}?draft_id={d1_id}",
        json={"status": "my_team", "drafted_pick": 1},
    )
    baseball_client.put(
        f"/api/baseball/draft/{judge['player_id']}?draft_id={d1_id}",
        json={"status": "drafted", "drafted_pick": 2},
    )

    # Draft #2 picks: Ohtani on my_team (#3), Skubal on my_team (#19)
    baseball_client.put(
        f"/api/baseball/draft/{ohtani['player_id']}?draft_id={d2_id}",
        json={"status": "my_team", "drafted_pick": 3},
    )
    baseball_client.put(
        f"/api/baseball/draft/{skubal['player_id']}?draft_id={d2_id}",
        json={"status": "my_team", "drafted_pick": 19},
    )

    # Verify per-draft isolation on board + rater + exposure badges
    b1 = baseball_client.get(f"/api/baseball/draft?draft_id={d1_id}").json()
    b2 = baseball_client.get(f"/api/baseball/draft?draft_id={d2_id}").json()
    assert b1["draft_id"] == d1_id
    assert [p["name"] for p in b1["my_team"]] == ["Shohei Ohtani"]
    assert [p["name"] for p in b1["drafted_others"]] == ["Aaron Judge"]

    assert b2["draft_id"] == d2_id
    assert {p["name"] for p in b2["my_team"]} == {"Shohei Ohtani", "Tarik Skubal"}
    assert len(b2["drafted_others"]) == 0

    rater_d2 = baseball_client.get(f"/api/baseball/rater?source=ATC&draft_id={d2_id}").json()
    ohtani_r2 = next(p for p in rater_d2["players"] if p["player_id"] == ohtani["player_id"])
    judge_r2 = next(p for p in rater_d2["players"] if p["player_id"] == judge["player_id"])
    assert ohtani_r2["draft_status"] == "my_team"
    assert ohtani_r2["exposure_count"] == 2
    assert ohtani_r2["exposure_total_drafts"] == 2
    assert ohtani_r2["exposure_pct"] == pytest.approx(100.0)
    assert judge_r2["draft_status"] == "available"  # Judge taken in D1, available in D2!

    # Verify /portfolio/exposure
    r_exp = baseball_client.get("/api/baseball/portfolio/exposure?source=ATC")
    assert r_exp.status_code == 200, r_exp.text
    exp = r_exp.json()
    assert exp["total_drafts"] == 2
    assert exp["unique_players_owned"] == 2
    ohtani_exp = next(p for p in exp["exposures"] if p["player_id"] == ohtani["player_id"])
    skubal_exp = next(p for p in exp["exposures"] if p["player_id"] == skubal["player_id"])
    assert ohtani_exp["owned_count"] == 2
    assert ohtani_exp["exposure_pct"] == pytest.approx(100.0)
    assert ohtani_exp["avg_pick"] == pytest.approx(2.0)
    assert skubal_exp["owned_count"] == 1
    assert skubal_exp["exposure_pct"] == pytest.approx(50.0)
    assert judge["player_id"] not in {p["player_id"] for p in exp["exposures"]}

    # Delete Draft #2 succeeds; deleting last remaining draft fails with 400
    r_del2 = baseball_client.delete(f"/api/baseball/drafts/{d2_id}")
    assert r_del2.status_code == 200
    r_del1 = baseball_client.delete(f"/api/baseball/drafts/{d1_id}")
    assert r_del1.status_code == 400


def test_breakout_radar_yoy_bat_tracking_velo_and_h2_surges(baseball_client):
    conn = database.get_connection()
    try:
        now = "2026-12-06T00:00:00Z"
        conn.execute(
            """
            INSERT INTO baseball_players (mlbam_id, name, name_norm, team, positions, primary_pos, player_type, age, adp, updated_at)
            VALUES (900001, 'Victor Robles Jr.', 'victorrobles', 'SEA', 'OF', 'OF', 'batter', 24, 240.0, ?)
            """,
            (now,),
        )
        bat_id = int(conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"])

        conn.execute(
            """
            INSERT INTO baseball_players (mlbam_id, name, name_norm, team, positions, primary_pos, player_type, age, adp, updated_at)
            VALUES (900002, 'Shane Baz Jr.', 'shanebaz', 'TB', 'SP', 'SP', 'pitcher', 25, 225.0, ?)
            """,
            (now,),
        )
        pit_id = int(conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"])

        # 2025 baseline stats
        conn.execute(
            """
            INSERT INTO baseball_season_stats (
                player_id, season, player_type, pa, ab, ops, avg, barrel_pct, bat_speed, k_pct, updated_at
            ) VALUES (?, 2025, 'batter', 320, 290, .710, .248, 6.2, 73.4, 24.5, ?)
            """,
            (bat_id, now),
        )
        conn.execute(
            """
            INSERT INTO baseball_season_stats (
                player_id, season, player_type, ip, era, fb_velo, k_bb_pct, updated_at
            ) VALUES (?, 2025, 'pitcher', 90.0, 4.10, 95.2, 14.0, ?)
            """,
            (pit_id, now),
        )

        # 2026 expanded breakout stats (+3.5% Barrel%, +1.8 mph Bat Speed, -4% K%, 29.4 Sprint Speed, 2H OPS surge)
        conn.execute(
            """
            INSERT INTO baseball_season_stats (
                player_id, season, player_type, pa, ab, hr, ops, avg, obp, slg, woba,
                xwoba, barrel_pct, hard_hit_pct, bat_speed, squared_up_pct, sprint_speed, k_pct,
                h2_pa, h2_ops, updated_at
            ) VALUES (?, 2026, 'batter', 450, 405, 19, .785, .270, .340, .445, .340,
                      .362, 9.7, 46.5, 75.2, 29.5, 29.4, 20.5, 190, .875, ?)
            """,
            (bat_id, now),
        )
        # Pitcher (+1.6 mph FB Velo, +4.2% K-BB%, 31.5% Whiff%, 2H 2.45 ERA)
        conn.execute(
            """
            INSERT INTO baseball_season_stats (
                player_id, season, player_type, gs, ip, w, k, era, whip, xera,
                k_bb_pct, fb_velo, whiff_pct, barrel_pct, h2_ip, h2_era, updated_at
            ) VALUES (?, 2026, 'pitcher', 24, 138.0, 10, 162, 3.65, 1.12, 3.15,
                      18.2, 96.8, 31.5, 5.1, 62.0, 2.45, ?)
            """,
            (pit_id, now),
        )
        conn.commit()
    finally:
        conn.close()

    r_bat = baseball_client.get("/api/baseball/radar?player_type=batter")
    assert r_bat.status_code == 200, r_bat.text
    bat_data = r_bat.json()
    assert bat_data["prev_season"] == 2025
    bat_cand = next(p for p in bat_data["buy_low"] if p["player_id"] == bat_id)
    assert "skill_jump" in bat_cand["archetypes"]
    assert "tools_stuff" in bat_cand["archetypes"]
    assert "deep_stash" in bat_cand["archetypes"]
    assert bat_cand["deltas"]["yoy_barrel"] == pytest.approx(3.5)
    assert bat_cand["deltas"]["yoy_bat_speed"] == pytest.approx(1.8)
    assert bat_cand["deltas"]["h2_ops_delta"] == pytest.approx(0.09)

    r_bat_sj = baseball_client.get("/api/baseball/radar?player_type=batter&archetype=skill_jump")
    assert r_bat_sj.status_code == 200
    assert bat_id in {p["player_id"] for p in r_bat_sj.json()["buy_low"]}

    r_pit_sj = baseball_client.get("/api/baseball/radar?player_type=pitcher&archetype=skill_jump")
    assert r_pit_sj.status_code == 200
    pit_cand = next(p for p in r_pit_sj.json()["buy_low"] if p["player_id"] == pit_id)
    assert pit_cand["deltas"]["yoy_velo"] == pytest.approx(1.6)
    assert pit_cand["deltas"]["yoy_k_bb"] == pytest.approx(4.2)
    assert "skill_jump" in pit_cand["archetypes"]
    assert "tools_stuff" in pit_cand["archetypes"]

    # Tie Player Rater <-> Breakout Radar: give bat_id + pit_id projections & query /rater?radar=skill_jump
    conn = database.get_connection()
    try:
        conn.execute(
            """
            INSERT INTO baseball_projections (
                player_id, system_name, season, player_type, pa, ab, r, h, hr, rbi, sb, avg, ops, updated_at
            ) VALUES (?, 'ATC', 2027, 'batter', 540, 480, 74, 130, 22, 72, 24, .271, .810, '2026-12-06T00:00:00Z')
            """,
            (bat_id,),
        )
        conn.execute(
            """
            INSERT INTO baseball_projections (
                player_id, system_name, season, player_type, gs, ip, w, k, era, whip, k_bb_pct, updated_at
            ) VALUES (?, 'ATC', 2027, 'pitcher', 28, 165.0, 12, 185, 3.35, 1.11, 18.5, '2026-12-06T00:00:00Z')
            """,
            (pit_id,),
        )
        conn.commit()
    finally:
        conn.close()

    r_rater_sj = baseball_client.get("/api/baseball/rater?source=ATC&radar=skill_jump")
    assert r_rater_sj.status_code == 200, r_rater_sj.text
    rater_players = r_rater_sj.json()["players"]
    assert {p["player_id"] for p in rater_players} == {bat_id, pit_id}
    bat_r = next(p for p in rater_players if p["player_id"] == bat_id)
    assert bat_r["breakout_signal"] == "Buy Low"
    assert "skill_jump" in bat_r["breakout_archetypes"]
    assert len(bat_r["breakout_reasons"]) > 0

    r_bat2 = baseball_client.get("/api/baseball/radar?player_type=batter").json()
    bat_cand2 = next(p for p in r_bat2["buy_low"] if p["player_id"] == bat_id)
    assert bat_cand2["overall_rank"] >= 1
    assert bat_cand2["proj_stats"]["hr"] == pytest.approx(22.0)

    # Positional scarcity across /rater and /draft
    r_sc = baseball_client.get("/api/baseball/rater?source=ATC").json()
    d_sc = baseball_client.get("/api/baseball/draft?source=ATC").json()
    assert len(r_sc["positional_scarcity"]) == 8
    assert len(d_sc["positional_scarcity"]) == 8
    assert [row["position"] for row in d_sc["positional_scarcity"]] == [
        "C", "1B", "2B", "3B", "SS", "OF", "SP", "RP"
    ]
    assert all(row["drop_to_next_turn_z"] >= 0 for row in d_sc["positional_scarcity"])


def test_mlb_roster_sync_roster_resource_and_depth_charts(baseball_client, monkeypatch):
    # 1. Seed projections (ATC hitters + pitchers + extra relievers to test CL vs Committee)
    baseball_client.post(
        "/api/baseball/import/fangraphs",
        files={"file": ("atc_batters.csv", SAMPLE_BATTERS_ATC.encode("utf-8"), "text/csv")},
        data={"system_name": "ATC", "season": "2027", "import_kind": "projection"},
    )
    pitchers_csv = (
        SAMPLE_PITCHERS_ATC
        + "Tanner Scott,LAD,RP,0,66.0,4,0,12,8,78,24,46,20,2.73,1.06,10.64,2.85,1.6,95.0,17586,656945\n"
        + "Evan Phillips,LAD,RP,0,62.0,3,0,10,12,70,18,45,21,3.05,1.02,10.16,3.10,1.2,135.0,17478,623465\n"
        + "Gavin Stone,LAD,SP,0,45.0,3,2,0,0,40,12,40,18,3.60,1.16,8.00,3.55,0.6,280.0,29558,694813\n"
    )
    baseball_client.post(
        "/api/baseball/import/fangraphs",
        files={"file": ("atc_pitchers.csv", pitchers_csv.encode("utf-8"), "text/csv")},
        data={"system_name": "ATC", "season": "2027", "import_kind": "projection"},
    )

    # 2. Mock MLB API teams + 40Man + depthChart
    monkeypatch.setattr(
        rosters,
        "_fetch_mlb_teams_full",
        lambda timeout=15: [
            {"id": 147, "abbr": "NYY", "name": "New York Yankees"},
            {"id": 114, "abbr": "CLE", "name": "Cleveland Guardians"},
            {"id": 119, "abbr": "LAD", "name": "Los Angeles Dodgers"},
        ],
    )

    def fake_team_roster(team_id, roster_type, timeout=15):
        if team_id == 147 and roster_type == "40Man":
            return [
                {
                    "person": {"id": 592450, "fullName": "Aaron Judge"},
                    "position": {"abbreviation": "CF"},
                    "status": {"code": "A", "description": "Active"},
                }
            ]
        if team_id == 147 and roster_type == "depthChart":
            return [
                {
                    "person": {"id": 592450, "fullName": "Aaron Judge"},
                    "position": {"abbreviation": "CF"},
                    "status": {"code": "A", "description": "Active"},
                },
                {
                    "person": {"id": 999101, "fullName": "Spencer Jones"},
                    "position": {"abbreviation": "OF"},
                    "status": {"code": "NRI", "description": "Non-Roster Invitee"},
                },
            ]
        if team_id == 114 and roster_type == "40Man":
            return [
                {
                    "person": {"id": 661403, "fullName": "Emmanuel Clase"},
                    "position": {"abbreviation": "P"},
                    "status": {"code": "A", "description": "Active"},
                }
            ]
        if team_id == 119 and roster_type == "40Man":
            return [
                {
                    "person": {"id": 660271, "fullName": "Shohei Ohtani"},
                    "position": {"abbreviation": "DH"},
                    "status": {"code": "A", "description": "Active"},
                },
                {
                    "person": {"id": 694813, "fullName": "Gavin Stone"},
                    "position": {"abbreviation": "P"},
                    "status": {"code": "D60", "description": "60-Day Injured List"},
                },
                {
                    "person": {"id": 656945, "fullName": "Tanner Scott"},
                    "position": {"abbreviation": "P"},
                    "status": {"code": "A", "description": "Active"},
                },
                {
                    "person": {"id": 623465, "fullName": "Evan Phillips"},
                    "position": {"abbreviation": "P"},
                    "status": {"code": "A", "description": "Active"},
                },
            ]
        return []

    monkeypatch.setattr(rosters, "_fetch_team_roster", fake_team_roster)

    r_sync = baseball_client.post("/api/baseball/sync/rosters")
    assert r_sync.status_code == 200, r_sync.text
    sync_body = r_sync.json()
    assert sync_body["teams_synced"] == 3
    assert sync_body["players_matched"] >= 5
    assert sync_body["players_created"] == 1  # Spencer Jones NRI added cleanly
    assert sync_body["il_count"] == 1  # Gavin Stone IL-60

    # 3. Upload RosterResource CSV + Pasted text with team override
    rr_csv = (
        "Name,Team,Pos,BO,Role,Status,Platoon,Note\n"
        "Shohei Ohtani,LAD,DH,1,START,ACT,,Leadoff DH\n"
        "Gavin Stone,LAD,SP,,SP,IL-60,,Shoulder recovery - Mid-2026\n"
    )
    r_rr1 = baseball_client.post(
        "/api/baseball/import/roster-resource",
        files={"file": ("lad_rr.csv", rr_csv.encode("utf-8"), "text/csv")},
    )
    assert r_rr1.status_code == 200, r_rr1.text
    assert r_rr1.json()["imported_rows"] == 2
    assert r_rr1.json()["teams_touched"] == ["LAD"]

    rr_paste = (
        "LINEUP\n"
        "2. Aaron Judge (R) CF\n"
        "BULLPEN\n"
        "CL: Devin Williams\n"
    )
    # Test pasted text line parser with team override for NYY (Aaron Judge slot #2, Devin Williams CL)
    r_rr2 = baseball_client.post(
        "/api/baseball/import/roster-resource",
        data={"pasted_text": rr_paste, "team": "NYY"},
    )
    assert r_rr2.status_code == 200, r_rr2.text
    assert r_rr2.json()["imported_rows"] == 2

    # 4. Query Depth Charts and verify 30-team division layout, CL vs COMM, IL separation
    r_dc = baseball_client.get("/api/baseball/depth-charts?source=ATC")
    assert r_dc.status_code == 200, r_dc.text
    dc = r_dc.json()
    assert len(dc["teams"]) == 30
    assert dc["total_il_players"] >= 1
    assert dc["closer_committee_count"] >= 1  # LAD Tanner Scott (12 SV) + Evan Phillips (10 SV) -> COMM!

    lad = next(t for t in dc["teams"] if t["team"] == "LAD")
    assert lad["closer_summary"].startswith("Committee:")
    assert any(p["name"] == "Shohei Ohtani" and p["lineup_slot"] == 1 for p in lad["lineup"])
    assert any(p["name"] == "Gavin Stone" and p["roster_status"] == "IL-60" for p in lad["injured_list"])
    assert all(p["name"] != "Gavin Stone" for p in lad["rotation"])

    cle = next(t for t in dc["teams"] if t["team"] == "CLE")
    assert any(p["name"] == "Emmanuel Clase" and p["derived_role"] == "CL" for p in cle["bullpen"])

    nyy = next(t for t in dc["teams"] if t["team"] == "NYY")
    assert any(p["name"] == "Aaron Judge" and p["derived_role"] == "#2" for p in nyy["lineup"])
    assert any(p["name"] == "Devin Williams" and p["derived_role"] == "CL" for p in nyy["bullpen"])
    assert any(p["name"] == "Spencer Jones" and p["roster_status"] == "NRI" for p in nyy["minors_nri"])

    # 5. Query Player Rater with hide_il and role filters
    r_hide_il = baseball_client.get("/api/baseball/rater?source=ATC&hide_il=true").json()
    assert "Gavin Stone" not in {p["name"] for p in r_hide_il["players"]}

    r_only_il = baseball_client.get("/api/baseball/rater?source=ATC&role=il").json()
    assert {p["name"] for p in r_only_il["players"]} == {"Gavin Stone"}

    r_closers = baseball_client.get("/api/baseball/rater?source=ATC&role=closer").json()
    closer_names = {p["name"] for p in r_closers["players"]}
    assert "Emmanuel Clase" in closer_names
    assert "Tanner Scott" in closer_names
    assert "Evan Phillips" in closer_names


def test_baseball_news_rss_transactions_tagging_and_feed_crud(baseball_client, monkeypatch):
    media.invalidate_baseball_news_cache()

    # Seed players and tag Julio Rodriguez in Scratch Pad
    baseball_client.post(
        "/api/baseball/import/fangraphs",
        files={"file": ("atc_batters.csv", SAMPLE_BATTERS_ATC.encode("utf-8"), "text/csv")},
        data={"system_name": "ATC", "season": "2027", "import_kind": "projection"},
    )
    rater = baseball_client.get("/api/baseball/rater?source=ATC").json()
    jrod = next(p for p in rater["players"] if p["name"] == "Julio Rodriguez")
    judge = next(p for p in rater["players"] if p["name"] == "Aaron Judge")
    baseball_client.put(
        f"/api/baseball/draft/{jrod['player_id']}",
        json={"tag": "target", "auto_advance": False},
    )

    def fake_fetch_rss(publisher, category, url):
        if "mlbtraderumors" in url:
            xml = (
                "<rss version='2.0'><channel><title>MLBTR</title>"
                "<item>"
                "<title>Julio Rodriguez dealing with minor hamstring soreness ahead of Opening Day</title>"
                "<link>https://www.mlbtraderumors.com/2026/03/jrod.html</link>"
                "<description>Mariners say Julio Rodriguez is day-to-day with an oblique and hamstring check.</description>"
                "<pubDate>Fri, 20 Mar 2026 12:00:00 GMT</pubDate>"
                "</item>"
                "</channel></rss>"
            )
            items = media.parse_feed_xml(xml, publisher=publisher, category=category)
            assert "link" in items[0] and "url" not in items[0]
            return items
        return []

    monkeypatch.setattr(media, "_fetch_rss_feed", fake_fetch_rss)
    monkeypatch.setattr(
        media,
        "_fetch_mlb_transactions",
        lambda days=14: [
            {
                "title": "New York Yankees activated OF Aaron Judge from the 10-day injured list.",
                "url": "https://www.mlb.com/transactions",
                "publisher": "MLB Transactions",
                "category": "Official Wire",
                "published_at": "2026-03-21T10:00:00+00:00",
                "summary": "New York Yankees activated OF Aaron Judge from the 10-day injured list.",
                "tickers": [],
            }
        ],
    )

    # Verify default feeds seeded + player mention auto-tagging
    r_news = baseball_client.get("/api/baseball/news?refresh=true")
    assert r_news.status_code == 200, r_news.text
    news = r_news.json()
    assert len(news["feeds"]) == 9
    assert len(news["articles"]) == 2

    # Filter only_tagged -> Julio Rodriguez article only
    r_tagged = baseball_client.get("/api/baseball/news?only_tagged=true").json()
    assert len(r_tagged["articles"]) == 1
    assert r_tagged["articles"][0]["mentions_tagged"] is True
    assert r_tagged["articles"][0]["matched_players"][0]["name"] == "Julio Rodriguez"
    assert "injury" in r_tagged["articles"][0]["topics"]

    # Topic filter -> injury
    r_inj = baseball_client.get("/api/baseball/news?topic=injury").json()
    assert len(r_inj["articles"]) == 2

    # Single-player news endpoint
    r_jnews = baseball_client.get(f"/api/baseball/players/{judge['player_id']}/news").json()
    assert len(r_jnews) == 1
    assert "Aaron Judge" in r_jnews[0]["title"]

    # Add & delete custom RSS feed
    r_add = baseball_client.post(
        "/api/baseball/news/feeds",
        json={"publisher": "Lance Brozdowski", "url": "https://lancebrozdowski.substack.com/feed", "category": "Pitching"},
    )
    assert r_add.status_code == 200, r_add.text
    fid = r_add.json()["id"]
    assert baseball_client.delete(f"/api/baseball/news/feeds/{fid}").status_code == 200

    # Mocked Gemini AI Draft News Digest
    monkeypatch.setattr(media, "require_gemini_key", lambda conn: "fake-key")
    monkeypatch.setattr(
        media,
        "call_gemini_json",
        lambda api_key, prompt, temperature=0.2, timeout=45: {
            "headline": "Yankees activate Judge while Julio gets precautionary check",
            "injury_alerts": ["Julio Rodriguez hamstring soreness (day-to-day)"],
            "role_and_closer_shifts": ["No closer changes flagged"],
            "breakout_and_stash_buzz": ["Monitor Mariners OF depth"],
            "my_players_watch": ["Target Julio Rodriguez remains green for Opening Day"],
        },
    )
    r_dig = baseball_client.post("/api/baseball/news/digest")
    assert r_dig.status_code == 200, r_dig.text
    dig = r_dig.json()
    assert dig["headline"].startswith("Yankees activate Judge")
    assert len(dig["injury_alerts"]) == 1

    media.invalidate_baseball_news_cache()


def test_baseball_youtube_feed_channels_and_analyze_mocked(baseball_client, monkeypatch):
    media.invalidate_baseball_youtube_cache()

    baseball_client.post(
        "/api/baseball/import/fangraphs",
        files={"file": ("atc_batters.csv", SAMPLE_BATTERS_ATC.encode("utf-8"), "text/csv")},
        data={"system_name": "ATC", "season": "2027", "import_kind": "projection"},
    )
    rater = baseball_client.get("/api/baseball/rater?source=ATC").json()
    ohtani = next(p for p in rater["players"] if p["name"] == "Shohei Ohtani")

    # Skip network channel resolution in test
    monkeypatch.setattr(media, "_ensure_resolved_channels", lambda conn: media.list_baseball_youtube_channels(conn))
    monkeypatch.setattr(
        media,
        "_fetch_bb_channel_videos",
        lambda ch: (
            [
                {
                    "video_id": "bbVid123456",
                    "title": "Why Shohei Ohtani and Bobby Witt Jr. Anchor Round 1 in NFBC DC",
                    "channel_id": ch["channel_id"],
                    "channel_name": ch["name"],
                    "category": ch["category"],
                    "published_at": "2026-03-19T15:00:00+00:00",
                    "thumbnail_url": "https://i.ytimg.com/vi/bbVid123456/hqdefault.jpg",
                    "video_url": "https://www.youtube.com/watch?v=bbVid123456",
                    "description": "Deep dive into Shohei Ohtani and Bobby Witt Jr. Roto value.",
                    "tickers": [],
                }
            ]
            if "@RatesBarrels" in ch["channel_id"]
            else []
        ),
    )

    r_yt = baseball_client.get("/api/baseball/youtube?refresh=true")
    assert r_yt.status_code == 200, r_yt.text
    yt = r_yt.json()
    assert len(yt["channels"]) == 6
    assert len(yt["videos"]) == 1
    vid = yt["videos"][0]
    assert {m["name"] for m in vid["matched_players"]} >= {"Shohei Ohtani", "Bobby Witt Jr."}

    # Channel CRUD
    monkeypatch.setattr(
        media,
        "resolve_youtube_channel",
        lambda raw: ("UC9999999999999999999999", "Locked On Fantasy Baseball", "@LockedOnFantasyBaseball"),
    )
    r_ch = baseball_client.post(
        "/api/baseball/youtube/channels",
        json={"channel_input": "@LockedOnFantasyBaseball", "category": "Daily Pod"},
    )
    assert r_ch.status_code == 200, r_ch.text
    cid = r_ch.json()["channel_id"]
    assert baseball_client.delete(f"/api/baseball/youtube/channels/{cid}").status_code == 200

    # Mocked transcript + Gemini video breakdown
    monkeypatch.setattr(media, "_fetch_transcript_text", lambda video_id: "Shohei Ohtani steals 35 bases and hits 45 bombs. Bobby Witt Jr. is elite.")
    monkeypatch.setattr(media, "require_gemini_key", lambda conn: "fake-key")
    monkeypatch.setattr(
        media,
        "call_gemini_json",
        lambda api_key, prompt, temperature=0.2, timeout=45: {
            "summary": "Ohtani and Witt remain clear top-3 NFBC Draft Champions anchors.",
            "takeaways": ["Lock in 5-category speed early without sacrificing power."],
            "injury_role_alerts": [],
            "player_mentions": [
                {"name": "Shohei Ohtani", "verdict": "Target", "note": "Unmatched 45 HR / 35 SB ceiling"},
            ],
        },
    )

    r_an = baseball_client.post(
        "/api/baseball/youtube/analyze",
        json={"url_or_id": "https://www.youtube.com/watch?v=bbVid123456"},
    )
    assert r_an.status_code == 200, r_an.text
    an = r_an.json()
    assert an["video_id"] == "bbVid123456"
    ohtani_mention = next(m for m in an["player_mentions"] if m["name"] == "Shohei Ohtani")
    assert ohtani_mention["verdict"] == "Target"
    assert ohtani_mention["player_id"] == ohtani["player_id"]

    media.invalidate_baseball_youtube_cache()


def test_adp_sentinel_filtering_marcel_downweight_and_park_factors(baseball_client):
    # Pre-seed Statcast-Marcel weight at 1.0 as if MLB sync had already run
    r_cfg = baseball_client.put(
        "/api/baseball/settings",
        json={"consensus_weights": {"Statcast-Marcel": 1.0}},
    )
    assert r_cfg.status_code == 200

    sentinel_csv = (
        "Name,Team,POS,PA,AB,H,HR,R,RBI,SB,AVG,OBP,SLG,wOBA,wRC+,WAR,ADP,PlayerId,MLBAMID\n"
        "Aaron Judge,NYY,OF,670,550,175,52,125,130,8,.318,.445,.660,.455,205,9.5,2.1,15640,592450\n"
        "Cal Raleigh,SEA,C,580,505,118,34,76,94,4,.234,.315,.465,.335,121,4.6,999.0,21534,663728\n"
    )
    r_imp = baseball_client.post(
        "/api/baseball/import/fangraphs",
        files={"file": ("atc_batters.csv", sentinel_csv.encode("utf-8"), "text/csv")},
        data={"system_name": "ATC", "season": "2027", "import_kind": "projection"},
    )
    assert r_imp.status_code == 200, r_imp.text

    # Statcast-Marcel should be automatically zeroed once first FanGraphs system is imported
    settings = baseball_client.get("/api/baseball/settings").json()
    assert settings["consensus_weights"]["Statcast-Marcel"] == 0.0
    assert settings["consensus_weights"]["ATC"] == 1.0

    # Sentinel ADP >= 900 must be normalized to None
    rater = baseball_client.get("/api/baseball/rater?source=ATC").json()
    judge = next(p for p in rater["players"] if p["name"] == "Aaron Judge")
    raleigh = next(p for p in rater["players"] if p["name"] == "Cal Raleigh")
    assert judge["adp"] == pytest.approx(2.1, rel=1e-3)
    assert raleigh["adp"] is None

    # Park factors attached across rater, player detail, and depth charts
    assert "Yankee Stadium" in judge["park_factor"]["label"]
    assert judge["park_factor"]["hr"] > 105
    detail = baseball_client.get(f"/api/baseball/players/{judge['player_id']}?source=ATC").json()
    assert detail["player"]["park_factor"]["hr"] > 105
    dc = baseball_client.get("/api/baseball/depth-charts?source=ATC").json()
    nyy = next(t for t in dc["teams"] if t["team"] == "NYY")
    assert "Yankee Stadium" in nyy["park_factor"]["label"]


def test_adp_history_movers_and_draft_recommendations(baseball_client):
    baseball_client.post(
        "/api/baseball/import/fangraphs",
        files={"file": ("atc_batters.csv", SAMPLE_BATTERS_ATC.encode("utf-8"), "text/csv")},
        data={"system_name": "ATC", "season": "2027", "import_kind": "projection"},
    )
    baseball_client.post(
        "/api/baseball/import/fangraphs",
        files={"file": ("atc_pitchers.csv", SAMPLE_PITCHERS_ATC.encode("utf-8"), "text/csv")},
        data={"system_name": "ATC", "season": "2027", "import_kind": "projection"},
    )

    rater = baseball_client.get("/api/baseball/rater?source=ATC").json()
    julio = next(p for p in rater["players"] if p["name"] == "Julio Rodriguez")
    raleigh = next(p for p in rater["players"] if p["name"] == "Cal Raleigh")

    # Insert an earlier historical NFBC ADP snapshot (20 days ago) and a current one
    with database.get_connection() as conn:
        conn.execute(
            """
            INSERT INTO baseball_adp_history (player_id, source_name, snapshot_date, adp)
            VALUES (?, 'NFBC ADP', date('now', '-20 days'), 42.5)
            ON CONFLICT(player_id, snapshot_date, source_name) DO UPDATE SET adp = 42.5
            """,
            (julio["player_id"],),
        )
        conn.execute(
            """
            INSERT INTO baseball_adp_history (player_id, source_name, snapshot_date, adp)
            VALUES (?, 'NFBC ADP', date('now', '-20 days'), 35.0)
            ON CONFLICT(player_id, snapshot_date, source_name) DO UPDATE SET adp = 35.0
            """,
            (raleigh["player_id"],),
        )
        conn.execute(
            """
            INSERT INTO baseball_adp_history (player_id, source_name, snapshot_date, adp)
            VALUES (?, 'NFBC ADP', date('now'), 18.5)
            ON CONFLICT(player_id, snapshot_date, source_name) DO UPDATE SET adp = 18.5
            """,
            (julio["player_id"],),
        )
        conn.execute(
            """
            INSERT INTO baseball_adp_history (player_id, source_name, snapshot_date, adp)
            VALUES (?, 'NFBC ADP', date('now'), 55.0)
            ON CONFLICT(player_id, snapshot_date, source_name) DO UPDATE SET adp = 55.0
            """,
            (raleigh["player_id"],),
        )
        conn.commit()

    cons = baseball_client.get("/api/baseball/consensus").json()
    riser_names = [p["name"] for p in cons.get("adp_risers", [])]
    faller_names = [p["name"] for p in cons.get("adp_fallers", [])]
    assert "Julio Rodriguez" in riser_names
    assert "Cal Raleigh" in faller_names
    julio_riser = next(p for p in cons["adp_risers"] if p["name"] == "Julio Rodriguez")
    assert julio_riser["adp_delta"] == pytest.approx(24.0, abs=0.5)

    # Draft board includes Top-5 Co-Pilot recommendations with fit_reasons & category_deltas
    board = baseball_client.get("/api/baseball/draft?source=ATC").json()
    recs = board.get("recommendations", [])
    assert len(recs) >= 3
    assert all(isinstance(r["fit_reasons"], list) and len(r["fit_reasons"]) >= 1 for r in recs)
    assert all(isinstance(r["category_deltas"], dict) and len(r["category_deltas"]) >= 3 for r in recs)


def test_spring_stats_sync_and_player_compare_mocked(baseball_client, monkeypatch):
    baseball_client.post(
        "/api/baseball/import/fangraphs",
        files={"file": ("atc_batters.csv", SAMPLE_BATTERS_ATC.encode("utf-8"), "text/csv")},
        data={"system_name": "ATC", "season": "2027", "import_kind": "projection"},
    )
    rater = baseball_client.get("/api/baseball/rater?source=ATC").json()
    judge = next(p for p in rater["players"] if p["name"] == "Aaron Judge")
    ohtani = next(p for p in rater["players"] if p["name"] == "Shohei Ohtani")

    monkeypatch.setattr(mlb_sync, "_fetch_mlb_teams", lambda timeout=15: {147: "NYY", 119: "LAD", 116: "DET"})

    def fake_spring_splits(season: int, group: str, timeout: int = 15):
        if group == "hitting":
            return [
                {
                    "player": {"id": 592450, "fullName": "Aaron Judge"},
                    "team": {"id": 147},
                    "position": {"abbreviation": "OF"},
                    "stat": {
                        "gamesPlayed": 12,
                        "plateAppearances": 38,
                        "atBats": 31,
                        "homeRuns": 4,
                        "runs": 9,
                        "rbi": 11,
                        "stolenBases": 1,
                        "avg": ".355",
                        "ops": "1.180",
                    },
                },
                {
                    "player": {"id": 660271, "fullName": "Shohei Ohtani"},
                    "team": {"id": 119},
                    "position": {"abbreviation": "DH"},
                    "stat": {
                        "gamesPlayed": 10,
                        "plateAppearances": 32,
                        "atBats": 27,
                        "homeRuns": 3,
                        "runs": 7,
                        "rbi": 8,
                        "stolenBases": 4,
                        "avg": ".333",
                        "ops": "1.065",
                    },
                },
            ]
        return [
            {
                "player": {"id": 669373, "fullName": "Tarik Skubal"},
                "team": {"id": 116},
                "position": {"abbreviation": "P"},
                "stat": {
                    "gamesPlayed": 4,
                    "inningsPitched": "14.2",
                    "wins": 2,
                    "saves": 0,
                    "strikeOuts": 21,
                    "era": "1.23",
                    "whip": "0.75",
                },
            }
        ]

    monkeypatch.setattr(mlb_sync, "_fetch_mlb_spring_splits", fake_spring_splits)

    r_sp = baseball_client.post("/api/baseball/sync/spring", json={"season": 2026})
    assert r_sp.status_code == 200, r_sp.text
    sp = r_sp.json()
    assert sp["season"] == 2026
    assert sp["batters_synced"] == 2
    assert sp["pitchers_synced"] == 1

    # Player detail includes spring_stats + park_factor
    j_detail = baseball_client.get(f"/api/baseball/players/{judge['player_id']}?source=ATC").json()
    assert j_detail["spring_year"] == 2026
    assert j_detail["spring_stats"]["hr"] == 4
    assert "Yankee Stadium" in j_detail["player"]["park_factor"]["label"]

    # Compare endpoint returns multiple side-by-side profiles
    r_cmp = baseball_client.get(
        f"/api/baseball/compare?player_ids={judge['player_id']},{ohtani['player_id']}&source=ATC"
    )
    assert r_cmp.status_code == 200, r_cmp.text
    cmp_list = r_cmp.json()
    assert len(cmp_list) == 2
    assert {row["player"]["name"] for row in cmp_list} == {"Aaron Judge", "Shohei Ohtani"}
    assert all(row["spring_stats"] is not None for row in cmp_list)
    assert all(row["player"]["park_factor"] is not None for row in cmp_list)


def test_baseball_local_player_badges_and_cache(baseball_client, monkeypatch):
    r_bat = baseball_client.post(
        "/api/baseball/import/fangraphs",
        files={"file": ("atc_batters.csv", SAMPLE_BATTERS_ATC.encode("utf-8"), "text/csv")},
        data={"system_name": "ATC", "season": "2027", "import_kind": "projection"},
    )
    assert r_bat.status_code == 200, r_bat.text

    monkeypatch.setattr(
        media,
        "get_baseball_news",
        lambda conn, force_refresh=False: {
            "articles": [
                {
                    "title": "Spring Note",
                    "summary": "Aaron Judge crushed another HR in camp.",
                    "topics": ["Spring"],
                    "published_at": "2026-03-01T12:00:00Z",
                    "matched_players": [],
                }
            ]
        },
    )
    monkeypatch.setattr(
        media,
        "call_local_loaded_json",
        lambda conn, prompt, temperature=0.15, timeout=75: (
            {
                "badges": [
                    {
                        "player_name": "Aaron Judge",
                        "tag_type": "Lineup Boost",
                        "severity": "positive",
                        "note": "Locked into 2-hole with elite barrel rate.",
                        "source_title": "Spring Note",
                    }
                ]
            },
            "local/Phi-4-mini",
        ),
    )

    r_empty = baseball_client.get("/api/baseball/news/local-badges")
    assert r_empty.status_code == 200
    assert r_empty.json() is None

    r_post = baseball_client.post("/api/baseball/news/local-badges")
    assert r_post.status_code == 200, r_post.text
    body = r_post.json()
    assert body["model_used"] == "local/Phi-4-mini"
    assert body["cached"] is False
    assert len(body["badges"]) == 1
    assert body["badges"][0]["player_name"] == "Aaron Judge"
    assert body["badges"][0]["player_id"] is not None
    assert body["badges"][0]["tag_type"] == "Lineup Boost"

    r_cached = baseball_client.get("/api/baseball/news/local-badges")
    assert r_cached.status_code == 200
    assert r_cached.json()["cached"] is True






def test_baseball_adp_history_baseline_seed_and_utf8_feeds(tmp_path, monkeypatch):
    from app.apps.baseball import schema as bb_schema

    db_file = tmp_path / "seed_test.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db(db_file)

    conn = database.get_connection(db_file)
    try:
        conn.execute(
            """
            INSERT INTO baseball_players (name, name_norm, team, positions, primary_pos, player_type, adp, adp_min, adp_max, updated_at)
            VALUES ('Valid Player', 'validplayer', 'NYY', 'OF', 'OF', 'batter', 14.5, 10.0, 19.0, '2026-01-01'),
                   ('Sentinel Player', 'sentinelplayer', 'LAD', 'SP', 'SP', 'pitcher', 999.0, NULL, NULL, '2026-01-01')
            """
        )
        conn.commit()
        bb_schema.init_schema(conn)
        conn.commit()
        rows = conn.execute("SELECT * FROM baseball_adp_history").fetchall()
        assert len(rows) == 1
        assert float(rows[0]["adp"]) == pytest.approx(14.5)
        assert rows[0]["source_name"] == "NFBC ADP (baseline)"

        # Idempotent on re-run
        bb_schema.init_schema(conn)
        conn.commit()
        assert conn.execute("SELECT COUNT(*) FROM baseball_adp_history").fetchone()[0] == 1
    finally:
        conn.close()

    # Verify UTF-8 forced decoding on RSS + YouTube Atom fetches (prevents em-dash mojibake)
    rss_xml = (
        "<?xml version='1.0' encoding='utf-8'?><rss><channel>"
        "<item><title>Judge — Elite Power</title><link>https://example.com/1</link>"
        "<description>café — spring</description><pubDate>Mon, 01 Dec 2026 12:00:00 GMT</pubDate></item>"
        "</channel></rss>"
    ).encode("utf-8")
    yt_xml = (
        "<?xml version='1.0' encoding='utf-8'?><feed xmlns='http://www.w3.org/2005/Atom' xmlns:yt='http://www.youtube.com/xml/schemas/2015'>"
        "<entry><yt:videoId>vid12345678</yt:videoId><title>Draft Review — Roto</title>"
        "<link rel='alternate' href='https://www.youtube.com/watch?v=vid12345678'/>"
        "<published>2026-12-01T12:00:00Z</published></entry></feed>"
    ).encode("utf-8")

    class _MockBytesResp:
        def __init__(self, raw: bytes):
            self.status_code = 200
            self._raw = raw
            self.encoding = "ISO-8859-1"

        @property
        def text(self) -> str:
            return self._raw.decode(self.encoding or "ISO-8859-1", errors="replace")

    def _fake_get(url, **kwargs):
        if "youtube.com/feeds" in url:
            return _MockBytesResp(yt_xml)
        return _MockBytesResp(rss_xml)

    monkeypatch.setattr(media.requests, "get", _fake_get)
    monkeypatch.setattr(media, "validate_outbound_url", lambda u: u)

    rss_items = media._fetch_rss_feed("TestPub", "Strategy", "https://example.com/feed")
    assert len(rss_items) == 1
    assert "—" in rss_items[0]["title"]
    assert "â€”" not in rss_items[0]["title"]

    yt_items = media._fetch_bb_channel_videos({"channel_id": "UCtest123", "name": "TestCh", "category": "Draft"})
    assert len(yt_items) == 1
    assert "—" in yt_items[0]["title"]
    assert "â€”" not in yt_items[0]["title"]
