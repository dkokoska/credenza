from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.games import ai_themes, db as games_db, puzzles
from app.core import database


@pytest.fixture
def games_client(tmp_path, monkeypatch):
    core_db = tmp_path / "test_core.db"
    gdb = tmp_path / "test_games.db"
    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.setattr(games_db, "GAMES_DB_PATH", gdb)
    database.init_db(core_db)
    games_db.init_games_db(gdb)
    games_db._GAMES_INITIALIZED_PATHS.add(str(gdb.resolve()))
    return core_db, gdb, TestClient(main.app)


def test_sudoku_generator_uniqueness_and_hints(games_client):
    _, _, client = games_client

    for diff in ("easy", "medium", "hard", "expert"):
        puz = puzzles.generate_sudoku(difficulty=diff, seed=f"seed-{diff}")
        assert puzzles._count_sudoku_solutions(puz["givens"], limit=2) == 1
        hint = puzzles.get_sudoku_hint(puz["givens"], puz["solution"])
        assert hint is not None
        assert puz["solution"][hint["row"]][hint["col"]] == hint["value"]

    # Room creation never leaks solution to players
    r = client.post(
        "/api/games/rooms",
        json={
            "game_type": "sudoku",
            "mode": "race",
            "difficulty": "easy",
            "player_id": "p1",
            "player_name": "David",
        },
    )
    assert r.status_code == 200, r.text
    room = r.json()["room"]
    assert "solution" not in room["puzzle"]
    assert len(room["puzzle"]["givens"]) == 9


def test_all_builtin_crossword_packs_are_strictly_valid():
    min_words_expected = {"mini": 5, "midi": 9, "quick": 12, "standard": 16, "sunday": 22}
    for idx in range(len(puzzles._CROSSWORD_BANKS)):
        for sz in ("mini", "midi", "quick", "standard", "sunday"):
            cw = puzzles.generate_crossword(size=sz, pack_index=idx)
            sol = cw["solution"]
            rows, cols = cw["rows"], cw["cols"]
            across_map = {(c["row"], c["col"]): c for c in cw["clues"]["across"]}
            down_map = {(c["row"], c["col"]): c for c in cw["clues"]["down"]}

            assert len(across_map) >= 1 and len(down_map) >= 1, f"Pack {idx} {sz} missing crossing axis"
            assert (len(across_map) + len(down_map)) >= min_words_expected[sz]

            # Verify every contiguous horizontal run (>=2) matches an Across clue identically
            for r in range(rows):
                c = 0
                while c < cols:
                    if sol[r][c] != "#" and (c == 0 or sol[r][c - 1] == "#"):
                        cc = c
                        word = []
                        while cc < cols and sol[r][cc] != "#":
                            word.append(sol[r][cc])
                            cc += 1
                        if len(word) >= 2:
                            assert (r, c) in across_map, f"Unclued across run {''.join(word)} in pack {idx} {sz}"
                            assert across_map[(r, c)]["answer"] == "".join(word)
                        c = cc
                    else:
                        c += 1

            # Verify every contiguous vertical run (>=2) matches a Down clue identically
            for c in range(cols):
                r = 0
                while r < rows:
                    if sol[r][c] != "#" and (r == 0 or sol[r - 1][c] == "#"):
                        rr = r
                        word = []
                        while rr < rows and sol[rr][c] != "#":
                            word.append(sol[rr][c])
                            rr += 1
                        if len(word) >= 2:
                            assert (r, c) in down_map, f"Unclued down run {''.join(word)} in pack {idx} {sz}"
                            assert down_map[(r, c)]["answer"] == "".join(word)
                        r = rr
                    else:
                        r += 1


def test_wordle_duplicates_and_race_projection(games_client):
    # Duplicate letter scoring check
    assert puzzles.evaluate_wordle_guess("ALLEY", "APPLE") == ["green", "yellow", "gray", "yellow", "gray"]
    assert puzzles.evaluate_wordle_guess("APPLE", "APPLE") == ["green"] * 5

    _, _, client = games_client
    r_create = client.post(
        "/api/games/rooms",
        json={
            "game_type": "wordle",
            "mode": "race",
            "player_id": "p1",
            "player_name": "David",
            "options": {"custom_word": "APPLE"},
        },
    )
    assert r_create.status_code == 200
    code = r_create.json()["room"]["room_code"]
    assert r_create.json()["room"]["puzzle"]["target"] is None

    # Player 2 joins
    client.post(f"/api/games/rooms/{code}/join", json={"player_id": "p2", "player_name": "Wife"})

    # Player 1 guesses CRANE
    r_g1 = client.post(
        f"/api/games/rooms/{code}/action",
        json={"player_id": "p1", "action": "submit_guess", "payload": {"word": "CRANE"}},
    )
    assert r_g1.status_code == 200
    # Target still hidden until Player 1 wins or finishes
    assert r_g1.json()["room"]["puzzle"]["target"] is None

    # Player 2 checks room -> sees Player 1's color_grid, NOT Player 1's letters
    r_p2 = client.get(f"/api/games/rooms/{code}", params={"player_id": "p2"})
    p2_room = r_p2.json()["room"]
    assert p2_room["puzzle"]["target"] is None
    p1_view = p2_room["state"]["partner_grids"][0]
    assert len(p1_view["color_grid"]) == 1
    assert p1_view["color_grid"][0] == ["gray", "gray", "yellow", "gray", "green"]

    # Player 1 solves APPLE -> target unlocked & history recorded
    r_win = client.post(
        f"/api/games/rooms/{code}/action",
        json={"player_id": "p1", "action": "submit_guess", "payload": {"word": "APPLE"}},
    )
    assert r_win.json()["room"]["state"]["won"] is True
    assert r_win.json()["room"]["puzzle"]["target"] == "APPLE"


def test_connections_one_away_and_coop_solve(games_client):
    _, _, client = games_client
    r = client.post(
        "/api/games/rooms",
        json={
            "game_type": "connections",
            "mode": "coop",
            "player_id": "p1",
            "player_name": "David",
            "options": {"pack_index": 0},
        },
    )
    assert r.status_code == 200
    code = r.json()["room"]["room_code"]
    assert len(r.json()["room"]["puzzle"]["tiles"]) == 16
    assert r.json()["room"]["puzzle"]["groups"] == []  # hidden until solved

    # 3 Coffeehouse + 1 wrong -> One Away!
    r_one = client.post(
        f"/api/games/rooms/{code}/action",
        json={
            "player_id": "p1",
            "action": "submit_group",
            "payload": {"tiles": ["LATTE", "MOCHA", "AMERICANO", "SCONE"]},
        },
    )
    assert r_one.json()["room"]["state"]["last_feedback"] == "One away!"
    assert r_one.json()["room"]["state"]["mistakes_left"] == 3

    # Exact Coffeehouse solve
    r_ok = client.post(
        f"/api/games/rooms/{code}/action",
        json={
            "player_id": "p1",
            "action": "submit_group",
            "payload": {"tiles": ["LATTE", "MOCHA", "AMERICANO", "CORTADO"]},
        },
    )
    st = r_ok.json()["room"]["state"]
    assert len(st["solved_groups"]) == 1
    assert st["solved_groups"][0]["category"] == "Coffeehouse Orders"


def test_spectrum_trivia_and_wordhunt_two_device_privacy(games_client):
    _, _, client = games_client

    # 1. SPECTRUM: Clue Giver sees target, Guesser does not until lock_guess
    rs = client.post(
        "/api/games/rooms",
        json={"game_type": "spectrum", "player_id": "p1", "player_name": "David"},
    )
    scode = rs.json()["room"]["room_code"]
    client.post(f"/api/games/rooms/{scode}/join", json={"player_id": "p2", "player_name": "Sarah"})

    p1_view = client.get(f"/api/games/rooms/{scode}", params={"player_id": "p1"}).json()["room"]
    p2_view = client.get(f"/api/games/rooms/{scode}", params={"player_id": "p2"}).json()["room"]
    assert isinstance(p1_view["state"]["target"], int)
    assert p2_view["state"]["target"] is None

    secret_target = p1_view["state"]["target"]
    client.post(
        f"/api/games/rooms/{scode}/action",
        json={"player_id": "p2", "action": "lock_guess", "payload": {"position": secret_target}},
    )
    p2_after = client.get(f"/api/games/rooms/{scode}", params={"player_id": "p2"}).json()["room"]
    assert p2_after["state"]["phase"] == "revealed"
    assert p2_after["state"]["round_points"] == 4
    assert p2_after["state"]["target"] == secret_target

    # Next round swaps clue giver to p2
    r_next = client.post(
        f"/api/games/rooms/{scode}/action",
        json={"player_id": "p1", "action": "next_round"},
    )
    assert r_next.json()["room"]["state"]["clue_giver_id"] == "p2"

    # 2. TRIVIA: Hides correct_index and partner pick until both lock in
    rt = client.post(
        "/api/games/rooms",
        json={"game_type": "trivia", "mode": "duel", "player_id": "p1", "player_name": "David"},
    )
    tcode = rt.json()["room"]["room_code"]
    client.post(f"/api/games/rooms/{tcode}/join", json={"player_id": "p2", "player_name": "Sarah"})

    r_l1 = client.post(
        f"/api/games/rooms/{tcode}/action",
        json={"player_id": "p1", "action": "lock_answer", "payload": {"option_index": 0}},
    )
    assert r_l1.json()["room"]["state"]["phase"] == "answering"
    assert r_l1.json()["room"]["state"]["correct_index"] is None
    assert r_l1.json()["room"]["state"]["locked_players"] == {"p1": True, "p2": False}

    r_l2 = client.post(
        f"/api/games/rooms/{tcode}/action",
        json={"player_id": "p2", "action": "lock_answer", "payload": {"option_index": 1}},
    )
    assert r_l2.json()["room"]["state"]["phase"] == "revealed"
    assert isinstance(r_l2.json()["room"]["state"]["correct_index"], int)

    # 3. WORD HUNT: DFS validation + shared word cancellation
    board = [
        ["C", "A", "T", "S"],
        ["D", "O", "G", "E"],
        ["R", "A", "T", "S"],
        ["P", "I", "N", "E"],
    ]
    assert puzzles.find_word_on_board(board, "CATS") is not None
    assert puzzles.find_word_on_board(board, "ZZZZ") is None
    reconciled = puzzles.reconcile_wordhunt_scores(
        {"p1": ["CATS", "PINE"], "p2": ["CATS", "DOGE"]}
    )
    assert reconciled["p1"]["score"] == 1  # CATS cancelled, PINE = 1
    assert reconciled["p2"]["score"] == 1  # CATS cancelled, DOGE = 1


def test_websocket_two_device_live_sync(games_client):
    _, _, client = games_client
    r = client.post(
        "/api/games/rooms",
        json={
            "game_type": "sudoku",
            "mode": "coop",
            "difficulty": "easy",
            "player_id": "p1",
            "player_name": "David",
        },
    )
    code = r.json()["room"]["room_code"]

    with client.websocket_connect(f"/api/games/ws/{code}?player_id=p1&name=David") as ws1:
        init1 = ws1.receive_json()
        assert init1["type"] == "state"
        assert "solution" not in init1["room"]["puzzle"]

        with client.websocket_connect(f"/api/games/ws/{code}?player_id=p2&name=Sarah") as ws2:
            init2 = ws2.receive_json()
            assert init2["type"] == "state"
            # ws1 receives presence broadcast for Sarah joining
            upd1 = ws1.receive_json()
            names = {p["name"] for p in upd1["room"]["players"]}
            assert {"David", "Sarah"}.issubset(names)

            # David triggers a smart hint over WebSocket -> both devices receive updated board
            ws1.send_json({"type": "action", "action": "hint", "payload": {}})
            msg1 = ws1.receive_json()
            msg2 = ws2.receive_json()
            # Drain any pending presence frame from ws2 connect before checking
            while len(msg2["room"]["players"]) < 2 or msg2["room"]["state"]["hints_used"] < 1:
                msg2 = ws2.receive_json()
            while msg1["room"]["state"]["hints_used"] < 1:
                msg1 = ws1.receive_json()
            assert msg1["room"]["state"]["board"] == msg2["room"]["state"]["board"]


def test_gemini_custom_theme_generation_and_persistence(games_client, monkeypatch):
    core_db, _, client = games_client
    c_conn = database.get_connection(core_db)
    try:
        database.save_core_settings(c_conn, {"gemini_api_key": "fake-key-for-test"})
    finally:
        c_conn.close()

    def fake_gemini(api_key, parts_payload, **kwargs):
        txt = str(parts_payload[0]["text"])
        if "Connections" in txt:
            return {
                "title": "Coffee & Baseball",
                "groups": [
                    {"color": "yellow", "category": "Pitches", "items": ["SLIDER", "CURVE", "CUTTER", "FASTBALL"]},
                    {"color": "green", "category": "Coffee", "items": ["LATTE", "MOCHA", "ESPRESSO", "DRIP"]},
                    {"color": "blue", "category": "Mugs", "items": ["CERAMIC", "TRAVEL", "ENAMEL", "GLASS"]},
                    {"color": "purple", "category": "Ballparks", "items": ["FENWAY", "WRIGLEY", "PNC", "CAMDEN"]},
                ],
            }
        return {
            "title": "Cozy Movies",
            "entries": [
                {"word": "CINEMA", "clue": "Movie palace"},
                {"word": "SCENE", "clue": "Film sequence"},
                {"word": "ACTOR", "clue": "Film star"},
                {"word": "CAMERA", "clue": "Lens gear"},
                {"word": "SCRIPT", "clue": "Written lines"},
                {"word": "REEL", "clue": "Film spool"},
                {"word": "CAST", "clue": "Ensemble"},
            ],
        }

    monkeypatch.setattr(ai_themes, "_post_gemini_json", fake_gemini)

    r_ai = client.post(
        "/api/games/ai/theme",
        json={"game_type": "connections", "theme": "Coffee & Baseball", "size": "quick"},
    )
    assert r_ai.status_code == 200, r_ai.text
    cp = r_ai.json()["custom_puzzle"]
    assert cp["title"] == "Coffee & Baseball"

    r_list = client.get("/api/games/custom-puzzles")
    assert len(r_list.json()["custom_puzzles"]) == 1

    # Launch a room from the custom puzzle
    r_room = client.post(
        "/api/games/rooms",
        json={
            "game_type": "connections",
            "player_id": "p1",
            "player_name": "David",
            "options": {"custom_puzzle_id": cp["id"]},
        },
    )
    assert r_room.status_code == 200
    assert r_room.json()["room"]["title"] == "Coffee & Baseball"


def test_crossword_pencil_ping_and_word_completion_tracking(games_client):
    _, gdb, client = games_client

    r_status = client.get("/api/games/status")
    assert r_status.status_code == 200
    assert len(r_status.json()["crossword_themes"]) == len(puzzles._CROSSWORD_BANKS)

    r_cw = client.post(
        "/api/games/rooms",
        json={
            "game_type": "crossword",
            "mode": "coop",
            "difficulty": "standard",
            "player_id": "p1",
            "player_name": "David",
            "options": {"size": "standard", "pack_index": 0},
        },
    )
    assert r_cw.status_code == 200, r_cw.text
    room = r_cw.json()["room"]
    code = room["room_code"]
    assert room["puzzle"]["rows"] <= 13 and room["puzzle"]["cols"] <= 13
    first_clue = room["puzzle"]["clues"]["across"][0]

    # Join partner Sarah
    client.post(f"/api/games/rooms/{code}/join", json={"player_id": "p2", "player_name": "Sarah"})

    # Pencil draft on first cell
    r_p = client.post(
        f"/api/games/rooms/{code}/action",
        json={
            "player_id": "p1",
            "action": "set_cell",
            "payload": {"row": first_clue["row"], "col": first_clue["col"], "value": "X", "pencil": True},
        },
    )
    assert [first_clue["row"], first_clue["col"]] in r_p.json()["room"]["state"]["pencil_cells"]

    # Overwrite with Ink clears pencil mark
    r_ink = client.post(
        f"/api/games/rooms/{code}/action",
        json={
            "player_id": "p2",
            "action": "set_cell",
            "payload": {"row": first_clue["row"], "col": first_clue["col"], "value": "A", "pencil": False},
        },
    )
    st_ink = r_ink.json()["room"]["state"]
    assert [first_clue["row"], first_clue["col"]] not in st_ink["pencil_cells"]
    assert any(c["name"] == "Sarah" and c["cells_filled"] == 1 for c in st_ink["contributions"])

    # Ping partner to jump to clue
    r_ping = client.post(
        f"/api/games/rooms/{code}/action",
        json={
            "player_id": "p1",
            "action": "ping_clue",
            "payload": {
                "emoji": "🙋",
                "text": "Help on this clue!",
                "clue_number": first_clue["number"],
                "direction": "across",
                "row": first_clue["row"],
                "col": first_clue["col"],
            },
        },
    )
    assert r_ping.json()["room"]["state"]["last_ping"]["clue_number"] == first_clue["number"]

    # Word hint solves first_clue -> tracked in solved_clue_keys & filled_clue_keys
    word_cells = [[first_clue["row"], first_clue["col"] + i] for i in range(first_clue["length"])]
    r_hint = client.post(
        f"/api/games/rooms/{code}/action",
        json={"player_id": "p1", "action": "hint", "payload": {"kind": "word", "cells": word_cells}},
    )
    st_hint = r_hint.json()["room"]["state"]
    key = f"{first_clue['number']}-across"
    assert key in st_hint["solved_clue_keys"]
    assert key in st_hint["filled_clue_keys"]


def test_crossword_difficulties_easy_medium_hard(games_client):
    _, _, client = games_client

    # Easy crossword pre-fills ~22% starter letters without completing any full clue
    r_easy = client.post(
        "/api/games/rooms",
        json={
            "game_type": "crossword",
            "mode": "coop",
            "difficulty": "easy",
            "player_id": "p1",
            "player_name": "David",
            "options": {"size": "midi", "difficulty": "easy", "pack_index": 1},
        },
    )
    assert r_easy.status_code == 200, r_easy.text
    easy_room = r_easy.json()["room"]
    assert easy_room["puzzle"]["difficulty"] == "easy"
    starters = easy_room["state"]["starter_cells"]
    assert len(starters) >= 2
    assert easy_room["state"]["solved_clue_keys"] == []

    # Starter cells cannot be erased/overwritten
    sr, sc = starters[0]
    orig_letter = easy_room["state"]["grid"][sr][sc]
    assert orig_letter
    r_try = client.post(
        f"/api/games/rooms/{easy_room['room_code']}/action",
        json={"player_id": "p1", "action": "set_cell", "payload": {"row": sr, "col": sc, "value": ""}},
    )
    assert r_try.json()["room"]["state"]["grid"][sr][sc] == orig_letter

    # Hard crossword starts empty with difficulty="hard"
    r_hard = client.post(
        "/api/games/rooms",
        json={
            "game_type": "crossword",
            "mode": "coop",
            "difficulty": "hard",
            "player_id": "p1",
            "player_name": "David",
            "options": {"size": "quick", "difficulty": "hard", "pack_index": 2},
        },
    )
    assert r_hard.status_code == 200, r_hard.text
    hard_room = r_hard.json()["room"]
    assert hard_room["puzzle"]["difficulty"] == "hard"
    assert hard_room["state"]["starter_cells"] == []


def test_picture_crossword_packs_caption_masking_and_multimodal_upload(games_client, monkeypatch):
    import base64
    import io
    from PIL import Image

    core_db, _, client = games_client

    # Build a tiny real PNG bytes payload for testing normalization + multimodal vision path
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), color=(40, 120, 200)).save(buf, format="PNG")
    tiny_png_b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    tiny_data_url = f"data:image/png;base64,{tiny_png_b64}"

    # Mock Wikipedia topic image lookup so offline test runs stay fast & deterministic
    monkeypatch.setattr(
        puzzles,
        "fetch_wikipedia_topic_image",
        lambda q: {"data_url": tiny_data_url, "caption": f"Photo: {q}", "source": "wikipedia"},
    )
    monkeypatch.setattr(
        ai_themes,
        "fetch_wikipedia_topic_image",
        lambda q: {"data_url": tiny_data_url, "caption": f"Photo: {q}", "source": "wikipedia"},
    )

    r_status = client.get("/api/games/status")
    assert r_status.status_code == 200
    assert len(r_status.json()["picture_packs"]) == len(puzzles.CURATED_PICTURE_PACKS)

    # Validate all curated picture packs produce clean, valid grids
    for pidx in range(len(puzzles.CURATED_PICTURE_PACKS)):
        pcw = puzzles.generate_picture_crossword(pack_index=pidx, size="midi", difficulty="medium")
        assert pcw["image_data_url"] == tiny_data_url
        assert len(pcw["clues"]["across"]) >= 1 and len(pcw["clues"]["down"]) >= 1

    # Launch Einstein & Science picture crossword (pack 0)
    r_room = client.post(
        "/api/games/rooms",
        json={
            "game_type": "crossword",
            "mode": "coop",
            "difficulty": "medium",
            "player_id": "p1",
            "player_name": "David",
            "options": {"size": "midi", "difficulty": "medium", "picture_pack_index": 0},
        },
    )
    assert r_room.status_code == 200, r_room.text
    rm = r_room.json()["room"]
    assert rm["puzzle"]["image_data_url"] == tiny_data_url
    assert rm["puzzle"]["image_subject"] == "Science"
    # Caption hidden while puzzle is still active
    assert rm["puzzle"]["image_caption"] is None

    # Test uploaded photo with Gemini Vision multimodal call
    c_conn = database.get_connection(core_db)
    try:
        database.save_core_settings(c_conn, {"gemini_api_key": "fake-key-for-test"})
    finally:
        c_conn.close()

    mm_called = {"count": 0}

    def fake_multimodal(api_key, prompt, mime_type, file_bytes, **kwargs):
        mm_called["count"] += 1
        assert mime_type == "image/jpeg"
        assert len(file_bytes) > 0
        return {
            "title": "Einstein's Chalkboard",
            "entries": [
                {"word": "EINSTEIN", "clue": "📷 Nobel physicist pictured here"},
                {"word": "SCIENCE", "clue": "Subject of discovery"},
                {"word": "PHYSICS", "clue": "Relativity branch"},
                {"word": "ENERGY", "clue": "E in mc²"},
                {"word": "ATOM", "clue": "Tiny core"},
                {"word": "STAR", "clue": "Glowing sphere"},
            ],
        }

    monkeypatch.setattr(ai_themes, "call_gemini_multimodal_json", fake_multimodal)
    r_mm = client.post(
        "/api/games/ai/theme",
        json={
            "game_type": "crossword",
            "theme": "Science",
            "size": "midi",
            "difficulty": "medium",
            "include_picture": True,
            "hide_caption": False,
            "image_base64": tiny_data_url,
        },
    )
    assert r_mm.status_code == 200, r_mm.text
    assert mm_called["count"] == 1
    cp_id = r_mm.json()["custom_puzzle"]["id"]

    r_launch = client.post(
        "/api/games/rooms",
        json={
            "game_type": "crossword",
            "player_id": "p1",
            "player_name": "David",
            "options": {"custom_puzzle_id": cp_id},
        },
    )
    assert r_launch.status_code == 200
    launched = r_launch.json()["room"]
    assert launched["puzzle"]["image_data_url"].startswith("data:image/jpeg;base64,")
    assert launched["puzzle"]["image_caption"] == "Science"


def test_wordhunt_dictionary_big_boggle_missed_words_and_best_of_3(games_client):
    _, _, client = games_client

    # 1. ENABLE1 dictionary verification
    words_set, _ = puzzles._load_boggle_dictionary()
    assert len(words_set) > 100_000
    assert puzzles.is_valid_boggle_word("CATS") is True
    assert puzzles.is_valid_boggle_word("QUARTZ") is True
    assert puzzles.is_valid_boggle_word("SCIENCE") is True
    assert puzzles.is_valid_boggle_word("XQZ") is False
    assert puzzles.is_valid_boggle_word("ZZZZ") is False

    # 2. Create 5x5 Big Boggle Best-of-3 room (60s)
    r_create = client.post(
        "/api/games/rooms",
        json={
            "game_type": "wordhunt",
            "mode": "duel",
            "player_id": "p1",
            "player_name": "David",
            "options": {"board_size": 5, "duration_seconds": 60, "total_rounds": 3},
        },
    )
    assert r_create.status_code == 200, r_create.text
    rm = r_create.json()["room"]
    code = rm["room_code"]
    assert rm["puzzle"]["board_size"] == 5
    assert len(rm["puzzle"]["board"]) == 5
    assert rm["puzzle"]["min_word_len"] == 4
    assert rm["state"]["total_rounds"] == 3
    assert rm["state"]["round_index"] == 0

    client.post(f"/api/games/rooms/{code}/join", json={"player_id": "p2", "player_name": "Sarah"})

    # Solve actual board so we can test valid vs invalid submissions deterministically
    solved = puzzles.solve_boggle_board(rm["puzzle"]["board"], min_len=4)
    assert len(solved) >= 15
    valid_words = sorted(solved.keys(), key=lambda w: -len(w))
    p1_word = valid_words[0]
    p2_word = valid_words[1] if len(valid_words) > 1 else valid_words[0]

    # Short 3-letter word rejected on 5x5 (min_len=4)
    r_short = client.post(
        f"/api/games/rooms/{code}/action",
        json={"player_id": "p1", "action": "submit_word", "payload": {"word": "CAT"}},
    )
    assert r_short.json()["room"]["state"]["last_feedback"]["accepted"] is False
    assert "4 letters" in r_short.json()["room"]["state"]["last_feedback"]["reason"]

    # Gibberish word rejected by dictionary
    r_bad = client.post(
        f"/api/games/rooms/{code}/action",
        json={"player_id": "p1", "action": "submit_word", "payload": {"word": "XQZZ"}},
    )
    assert r_bad.json()["room"]["state"]["last_feedback"]["accepted"] is False
    assert "dictionary" in r_bad.json()["room"]["state"]["last_feedback"]["reason"].lower()

    # Valid dictionary words accepted
    r_ok1 = client.post(
        f"/api/games/rooms/{code}/action",
        json={"player_id": "p1", "action": "submit_word", "payload": {"word": p1_word}},
    )
    assert r_ok1.json()["room"]["state"]["last_feedback"]["accepted"] is True
    r_ok2 = client.post(
        f"/api/games/rooms/{code}/action",
        json={"player_id": "p2", "action": "submit_word", "payload": {"word": p2_word}},
    )
    assert r_ok2.json()["room"]["state"]["last_feedback"]["accepted"] is True

    # Finish Round 1 -> reveals reconciled paths, missed words, and cumulative match_scores (room stays active for Bo3)
    r_fin1 = client.post(
        f"/api/games/rooms/{code}/action",
        json={"player_id": "p1", "action": "finish_round", "payload": {"force": True}},
    )
    res1 = r_fin1.json()["room"]
    assert res1["status"] == "active"
    assert res1["state"]["phase"] == "results"
    assert res1["state"]["board_stats"]["total_possible_words"] == len(solved)
    assert len(res1["state"]["missed_words"]) >= 1
    assert len(res1["state"]["missed_words"][0]["path"]) >= 4
    assert len(res1["state"]["reconciled"]["p1"]["words"][0]["path"]) >= 4

    # Advance to Round 2 (keeping cumulative match_scores) and complete Round 2 & 3
    r_next2 = client.post(f"/api/games/rooms/{code}/action", json={"player_id": "p1", "action": "next_round"})
    rm2 = r_next2.json()["room"]
    assert rm2["state"]["round_index"] == 1
    assert rm2["state"]["phase"] == "playing"
    assert rm2["state"]["my_words"] == []

    client.post(f"/api/games/rooms/{code}/action", json={"player_id": "p1", "action": "finish_round", "payload": {"force": True}})
    client.post(f"/api/games/rooms/{code}/action", json={"player_id": "p1", "action": "next_round"})
    r_fin3 = client.post(
        f"/api/games/rooms/{code}/action",
        json={"player_id": "p1", "action": "finish_round", "payload": {"force": True}},
    )
    assert r_fin3.json()["room"]["status"] == "completed"
    assert r_fin3.json()["room"]["state"]["round_index"] == 2


def test_wordhunt_pause_resume_and_history_delete(games_client):
    _, _, client = games_client

    r = client.post(
        "/api/games/rooms",
        json={
            "game_type": "wordhunt",
            "mode": "duel",
            "difficulty": "4x4",
            "player_id": "p1",
            "player_name": "David",
            "options": {"board_size": 4, "duration_seconds": 120, "total_rounds": 1},
        },
    )
    assert r.status_code == 200
    room = r.json()["room"]
    code = room["room_code"]

    r_join = client.post(
        f"/api/games/rooms/{code}/join",
        json={"player_id": "p2", "player_name": "Wife"},
    )
    assert r_join.status_code == 200

    solved = puzzles.solve_boggle_board(room["puzzle"]["board"], min_len=3)
    assert len(solved) >= 1
    valid_word = sorted(solved.keys(), key=lambda w: -len(w))[0]

    # Pause as David -> freezes timer and blocks submissions
    r_pause = client.post(
        f"/api/games/rooms/{code}/action",
        json={"player_id": "p1", "action": "toggle_pause"},
    )
    assert r_pause.status_code == 200
    paused_state = r_pause.json()["room"]["state"]
    assert paused_state["paused"] is True
    assert paused_state["remaining_seconds_paused"] >= 1
    assert paused_state["paused_by"] == "David"

    r_blocked = client.post(
        f"/api/games/rooms/{code}/action",
        json={"player_id": "p1", "action": "submit_word", "payload": {"word": valid_word}},
    )
    blocked_state = r_blocked.json()["room"]["state"]
    assert blocked_state["my_words"] == []
    assert blocked_state["last_feedback"]["accepted"] is False
    assert "paused" in blocked_state["last_feedback"]["reason"].lower()

    # Resume as Wife -> unfreezes timer and restores round_started_at offset
    r_resume = client.post(
        f"/api/games/rooms/{code}/action",
        json={"player_id": "p2", "action": "toggle_pause"},
    )
    resumed_state = r_resume.json()["room"]["state"]
    assert resumed_state["paused"] is False
    assert resumed_state["remaining_seconds_paused"] is None

    r_sub = client.post(
        f"/api/games/rooms/{code}/action",
        json={"player_id": "p1", "action": "submit_word", "payload": {"word": valid_word}},
    )
    sub_state = r_sub.json()["room"]["state"]
    assert len(sub_state["my_words"]) == 1
    assert sub_state["last_feedback"]["accepted"] is True

    # Complete match -> recorded in history, then delete that history entry
    r_fin = client.post(
        f"/api/games/rooms/{code}/action",
        json={"player_id": "p1", "action": "finish_round", "payload": {"force": True}},
    )
    assert r_fin.json()["room"]["status"] == "completed"

    hist_res = client.get("/api/games/history").json()
    before_total = hist_res["summary"]["total_games"]
    assert len(hist_res["history"]) >= 1
    target_id = hist_res["history"][0]["id"]

    del_res = client.delete(f"/api/games/history/{target_id}")
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True

    del_again = client.delete(f"/api/games/history/{target_id}")
    assert del_again.status_code == 404

    hist_after = client.get("/api/games/history").json()
    assert hist_after["summary"]["total_games"] == before_total - 1
    assert all(item["id"] != target_id for item in hist_after["history"])


def test_p0_p1_gameplay_and_lifecycle_fixes(games_client):
    from datetime import datetime, timedelta, timezone
    from app.apps.games import db as games_db

    _, games_db_path, client = games_client

    # 1. Wordle: dictionary validation, duplicate blocking, and Race no-spoiler
    rw = client.post(
        "/api/games/rooms",
        json={
            "game_type": "wordle",
            "mode": "race",
            "player_id": "p1",
            "player_name": "Alice",
            "options": {"custom_word": "APPLE"},
        },
    )
    wcode = rw.json()["room"]["room_code"]
    client.post(f"/api/games/rooms/{wcode}/join", json={"player_id": "p2", "player_name": "Bob"})

    r_bad = client.post(
        f"/api/games/rooms/{wcode}/action",
        json={"player_id": "p1", "action": "submit_guess", "payload": {"word": "QXJVK"}},
    )
    assert r_bad.status_code == 400
    assert "dictionary" in r_bad.json()["detail"].lower()

    assert (
        client.post(
            f"/api/games/rooms/{wcode}/action",
            json={"player_id": "p1", "action": "submit_guess", "payload": {"word": "CRANE"}},
        ).status_code
        == 200
    )
    r_dup = client.post(
        f"/api/games/rooms/{wcode}/action",
        json={"player_id": "p1", "action": "submit_guess", "payload": {"word": "CRANE"}},
    )
    assert r_dup.status_code == 400

    # Alice solves APPLE -> target revealed to Alice, STILL hidden to unfinished Bob
    r_win = client.post(
        f"/api/games/rooms/{wcode}/action",
        json={"player_id": "p1", "action": "submit_guess", "payload": {"word": "APPLE"}},
    )
    assert r_win.json()["room"]["puzzle"]["target"] == "APPLE"
    bob_view = client.get(f"/api/games/rooms/{wcode}", params={"player_id": "p2"}).json()["room"]
    assert bob_view["puzzle"]["target"] is None
    assert bob_view["state"]["winner_name"] == "Alice"

    # Active rooms list excludes completed rooms (Wordle is now completed)
    active_codes = {rm["room_code"] for rm in client.get("/api/games/rooms").json()["rooms"]}
    assert wcode not in active_codes

    # 2. Connections: reject solved tiles + Race no-spoiler
    rc = client.post(
        "/api/games/rooms",
        json={
            "game_type": "connections",
            "mode": "race",
            "player_id": "p1",
            "player_name": "Alice",
            "options": {"pack_index": 0},
        },
    )
    ccode = rc.json()["room"]["room_code"]
    client.post(f"/api/games/rooms/{ccode}/join", json={"player_id": "p2", "player_name": "Bob"})

    gconn = games_db.get_games_connection(games_db_path)
    try:
        full_conn = games_db.load_room(gconn, ccode)
        groups = full_conn["puzzle"]["groups"]
    finally:
        gconn.close()

    # Solve all 4 groups for Alice
    for grp in groups:
        res_g = client.post(
            f"/api/games/rooms/{ccode}/action",
            json={"player_id": "p1", "action": "submit_group", "payload": {"tiles": grp["items"]}},
        )
        assert res_g.status_code == 200

    # Re-submitting solved tiles fails
    r_solved = client.post(
        f"/api/games/rooms/{ccode}/action",
        json={"player_id": "p2", "action": "submit_group", "payload": {"tiles": groups[0]["items"]}},
    )
    assert r_solved.status_code == 200
    r_reuse = client.post(
        f"/api/games/rooms/{ccode}/action",
        json={"player_id": "p2", "action": "submit_group", "payload": {"tiles": groups[0]["items"]}},
    )
    assert r_reuse.status_code == 400

    # Bob hasn't finished -> still cannot see all 4 groups even though room is completed
    bob_conn = client.get(f"/api/games/rooms/{ccode}", params={"player_id": "p2"}).json()["room"]
    assert len(bob_conn["puzzle"]["groups"]) == 1
    assert bob_conn["state"]["winner_name"] == "Alice"

    # 3. Sudoku: Erase clears notes + Hint fixes wrong entry before empty + completed lock
    rsud = client.post(
        "/api/games/rooms",
        json={"game_type": "sudoku", "mode": "coop", "difficulty": "easy", "player_id": "p1", "player_name": "Alice"},
    )
    scode = rsud.json()["room"]["room_code"]
    gconn = games_db.get_games_connection(games_db_path)
    try:
        full_sud = games_db.load_room(gconn, scode)
        givens = full_sud["puzzle"]["givens"]
        sol = full_sud["puzzle"]["solution"]
    finally:
        gconn.close()

    empty_cell = next((r, c) for r in range(9) for c in range(9) if givens[r][c] == 0)
    er, ec = empty_cell
    client.post(
        f"/api/games/rooms/{scode}/action",
        json={"player_id": "p1", "action": "toggle_note", "payload": {"row": er, "col": ec, "value": 4}},
    )
    r_erase = client.post(
        f"/api/games/rooms/{scode}/action",
        json={"player_id": "p1", "action": "set_cell", "payload": {"row": er, "col": ec, "value": 0}},
    )
    assert r_erase.json()["room"]["state"]["notes"][er][ec] == []

    wrong_val = (sol[er][ec] % 9) + 1
    client.post(
        f"/api/games/rooms/{scode}/action",
        json={"player_id": "p1", "action": "set_cell", "payload": {"row": er, "col": ec, "value": wrong_val}},
    )
    r_hint = client.post(f"/api/games/rooms/{scode}/action", json={"player_id": "p1", "action": "hint"})
    hint_obj = r_hint.json()["room"]["state"]["last_hint"]
    assert hint_obj["row"] == er and hint_obj["col"] == ec and hint_obj["value"] == sol[er][ec]

    # 4. Spectrum: dial 0 projection + Clue Giver blocked + next_round phase guard
    rsp = client.post(
        "/api/games/rooms",
        json={"game_type": "spectrum", "player_id": "p1", "player_name": "Alice"},
    )
    spcode = rsp.json()["room"]["room_code"]
    client.post(f"/api/games/rooms/{spcode}/join", json={"player_id": "p2", "player_name": "Bob"})

    r_zero = client.post(
        f"/api/games/rooms/{spcode}/action",
        json={"player_id": "p2", "action": "set_dial", "payload": {"position": 0}},
    )
    assert r_zero.json()["room"]["state"]["dial_position"] == 0

    # Clue giver cannot lock guess in 2-player game
    r_cg_lock = client.post(
        f"/api/games/rooms/{spcode}/action",
        json={"player_id": "p1", "action": "lock_guess", "payload": {"position": 50}},
    )
    assert r_cg_lock.json()["room"]["state"]["phase"] == "guessing"

    # next_round ignored before phase == revealed
    r_skip = client.post(f"/api/games/rooms/{spcode}/action", json={"player_id": "p1", "action": "next_round"})
    assert r_skip.json()["room"]["state"]["round_index"] == 0

    # 5. Trivia: final question auto-completes + ties go to scoreboard ties (not wins_by_player["Tie"])
    rtr = client.post(
        "/api/games/rooms",
        json={
            "game_type": "trivia",
            "mode": "duel",
            "player_id": "p1",
            "player_name": "Alice",
            "options": {"count": 1},
        },
    )
    tcode = rtr.json()["room"]["room_code"]
    client.post(f"/api/games/rooms/{tcode}/join", json={"player_id": "p2", "player_name": "Bob"})
    client.post(f"/api/games/rooms/{tcode}/action", json={"player_id": "p1", "action": "lock_answer", "payload": {"option_index": 0}})
    r_tr_end = client.post(f"/api/games/rooms/{tcode}/action", json={"player_id": "p2", "action": "lock_answer", "payload": {"option_index": 0}})
    tr_room = r_tr_end.json()["room"]
    assert tr_room["status"] == "completed"
    assert tr_room["state"]["winner_name"] == "Tie"

    hist_sum = client.get("/api/games/history").json()["summary"]
    assert "Tie" not in (hist_sum.get("wins_by_player") or {})
    assert (hist_sum.get("ties") or 0) >= 1

    # Leave room endpoint removes player cleanly
    r_leave = client.post(f"/api/games/rooms/{spcode}/leave", json={"player_id": "p2"})
    assert r_leave.status_code == 200
    sp_after_leave = client.get(f"/api/games/rooms/{spcode}", params={"player_id": "p1"}).json()["room"]
    assert [p["id"] for p in sp_after_leave["players"]] == ["p1"]

    # 6. Word Hunt: pausing after timer expires finalizes instead of resurrecting
    rwh = client.post(
        "/api/games/rooms",
        json={
            "game_type": "wordhunt",
            "mode": "duel",
            "player_id": "p1",
            "player_name": "Alice",
            "options": {"duration_seconds": 60, "total_rounds": 1},
        },
    )
    whcode = rwh.json()["room"]["room_code"]
    gconn = games_db.get_games_connection(games_db_path)
    try:
        wh_room = games_db.load_room(gconn, whcode)
        wh_room["state"]["round_started_at"] = (datetime.now(timezone.utc) - timedelta(seconds=90)).isoformat()
        games_db.save_room(gconn, wh_room)
    finally:
        gconn.close()

    r_exp_pause = client.post(
        f"/api/games/rooms/{whcode}/action",
        json={"player_id": "p1", "action": "toggle_pause"},
    )
    assert r_exp_pause.json()["room"]["state"]["phase"] == "results"
    assert r_exp_pause.json()["room"]["state"]["paused"] is False


def test_games_agent_meta_and_tools(games_client):
    from app.core.agent_toolkits import _exec_games_tool

    core_db, _, client = games_client

    # 1. Agent metadata endpoint
    meta_res = client.get("/api/agents/games/meta")
    assert meta_res.status_code == 200
    meta = meta_res.json()
    assert meta["app_id"] == "games"
    assert meta["accent"] == "emerald"
    assert "launch_game_room" in meta["tools"]
    assert "inspect_room_for_hints" in meta["tools"]
    assert len(meta["sample_prompts"]) == 4

    c_conn = database.get_connection(core_db)
    try:
        cards = {}

        # 2. Launch Wordle room via tool -> returns clickable action card
        out_w, _ = _exec_games_tool(
            c_conn,
            "launch_game_room",
            {
                "game_type": "wordle",
                "mode": "race",
                "player_id": "p1",
                "player_name": "Alice",
                "custom_word": "APPLE",
            },
            cards,
        )
        wcode = out_w["room_code"]
        assert f"launch-{wcode}".lower() in cards
        assert cards[f"launch-{wcode}".lower()]["action_hash"] == f"#/games?room={wcode}"

        # 3. Spoiler-free Wordle hint inspection NEVER leaks target
        hint_w, _ = _exec_games_tool(
            c_conn,
            "inspect_room_for_hints",
            {"room_code": wcode, "player_id": "p1"},
            cards,
        )
        assert "target" not in hint_w
        assert "APPLE" not in str(hint_w)

        # 4. Launch Connections room + spoiler-free hint omits 4-word answer arrays
        out_c, _ = _exec_games_tool(
            c_conn,
            "launch_game_room",
            {"game_type": "connections", "mode": "coop", "player_id": "p1", "player_name": "Alice"},
            cards,
        )
        ccode = out_c["room_code"]
        hint_c, _ = _exec_games_tool(
            c_conn,
            "inspect_room_for_hints",
            {"room_code": ccode, "player_id": "p1"},
            cards,
        )
        assert len(hint_c["unsolved_group_themes"]) == 4
        assert all("items" not in grp for grp in hint_c["unsolved_group_themes"])

        # 5. Scoreboard, built-in packs, and custom puzzle listing tools
        sb, _ = _exec_games_tool(c_conn, "get_scoreboard_and_history", {"limit": 10}, cards)
        assert "summary" in sb and "recent_matches" in sb
        packs, _ = _exec_games_tool(c_conn, "list_builtin_packs", {}, cards)
        assert len(packs["crossword_themes"]) >= 1
        assert len(packs["picture_packs"]) >= 1
        cust, _ = _exec_games_tool(c_conn, "list_saved_custom_puzzles", {}, cards)
        assert cust["count"] == 0
    finally:
        c_conn.close()


def test_parlor_local_bot_play_and_ai_judge(games_client, monkeypatch):
    _, _, client = games_client

    def _fake_local_llm(conn, prompt, temperature=0.3, timeout=30):
        if "Trivia Question:" in prompt:
            return ({"choice_index": 1, "quip": "Easy trivia snag!"}, "local/Phi-4-mini")
        if "Word Hunt candidate words" in prompt:
            after_colon = prompt.split("board: ", 1)[1].split("\n", 1)[0]
            words = [w.strip() for w in after_colon.split(",") if w.strip()][:3]
            return ({"selected_words": words, "quip": "Fast thumbs!"}, "local/Phi-4-mini")
        if "Category / Prompt:" in prompt:
            return (
                {
                    "winner": "Alice",
                    "summary": "Alice crushed it.",
                    "scores": [
                        {"player": "Alice", "score": 9, "commentary": "Clever."},
                        {"player": "Bob", "score": 7, "commentary": "Fun."},
                    ],
                },
                "local/Phi-4-mini",
            )
        raise AssertionError(f"Unexpected prompt: {prompt[:80]}")

    monkeypatch.setattr(ai_themes, "call_local_loaded_json", _fake_local_llm)

    # 1. Trivia Local Bot Rival
    rt = client.post(
        "/api/games/rooms",
        json={"game_type": "trivia", "mode": "duel", "player_id": "p1", "player_name": "Alice"},
    )
    assert rt.status_code == 200, rt.text
    tcode = rt.json()["room"]["room_code"]

    r_tbot = client.post(
        f"/api/games/rooms/{tcode}/bot-play",
        json={"player_id": "p1", "difficulty": "sharp"},
    )
    assert r_tbot.status_code == 200, r_tbot.text
    tbot = r_tbot.json()
    assert tbot["bot_player_id"] == "bot_local"
    assert tbot["choice_index"] == 1
    assert tbot["model_used"] == "local/Phi-4-mini"
    assert any(p["id"] == "bot_local" for p in tbot["room"]["players"])
    assert tbot["room"]["state"]["locked_players"]["bot_local"] is True

    # 2. Word Hunt Local Bot Rival
    rw = client.post(
        "/api/games/rooms",
        json={"game_type": "wordhunt", "mode": "duel", "player_id": "p1", "player_name": "Alice"},
    )
    assert rw.status_code == 200, rw.text
    wcode = rw.json()["room"]["room_code"]

    r_wbot = client.post(
        f"/api/games/rooms/{wcode}/bot-play",
        json={"player_id": "p1", "difficulty": "sharp"},
    )
    assert r_wbot.status_code == 200, r_wbot.text
    wbot = r_wbot.json()
    assert len(wbot["submitted_words"]) >= 1
    assert wbot["room"]["state"]["player_word_counts"]["bot_local"] >= 1

    # 3. Free-form Local AI Couch Judge
    r_judge = client.post(
        "/api/games/ai/judge",
        json={
            "prompt": "Best absurd excuse for being late",
            "entries": [
                {"player": "Alice", "answer": "My sourdough starter escaped."},
                {"player": "Bob", "answer": "Traffic was wild."},
            ],
        },
    )
    assert r_judge.status_code == 200, r_judge.text
    judge = r_judge.json()
    assert judge["winner"] == "Alice"
    assert len(judge["scores"]) == 2
    assert judge["model_used"] == "local/Phi-4-mini"

