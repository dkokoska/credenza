import base64
from datetime import date
import gzip
import hashlib
import io
from pathlib import Path
import random
from typing import Any, Dict, List, Optional, Tuple

import requests


def _make_rng(seed: Optional[Any] = None, daily_salt: Optional[str] = None) -> random.Random:
    if seed is not None:
        return random.Random(str(seed))
    if daily_salt:
        digest = hashlib.sha256(f"{daily_salt}:{date.today().isoformat()}".encode("utf-8")).hexdigest()
        return random.Random(int(digest[:16], 16))
    return random.Random()


# ==============================================================================
# 1. SUDOKU
# ==============================================================================

_SUDOKU_CLUES = {
    "easy": 42,
    "medium": 34,
    "hard": 28,
    "expert": 24,
}


def _solve_sudoku_random(rng: random.Random) -> List[List[int]]:
    grid = [[0] * 9 for _ in range(9)]
    row_mask = [0] * 9
    col_mask = [0] * 9
    box_mask = [0] * 9

    def place(idx: int) -> bool:
        if idx == 81:
            return True
        r, c = divmod(idx, 9)
        b = (r // 3) * 3 + (c // 3)
        used = row_mask[r] | col_mask[c] | box_mask[b]
        nums = [n for n in range(1, 10) if not (used & (1 << n))]
        rng.shuffle(nums)
        for n in nums:
            bit = 1 << n
            grid[r][c] = n
            row_mask[r] |= bit
            col_mask[c] |= bit
            box_mask[b] |= bit
            if place(idx + 1):
                return True
            grid[r][c] = 0
            row_mask[r] &= ~bit
            col_mask[c] &= ~bit
            box_mask[b] &= ~bit
        return False

    place(0)
    return grid


def _count_sudoku_solutions(puzzle: List[List[int]], limit: int = 2) -> int:
    row_mask = [0] * 9
    col_mask = [0] * 9
    box_mask = [0] * 9
    empties: List[Tuple[int, int]] = []

    for r in range(9):
        for c in range(9):
            val = puzzle[r][c]
            if val == 0:
                empties.append((r, c))
            else:
                bit = 1 << val
                b = (r // 3) * 3 + (c // 3)
                if (row_mask[r] & bit) or (col_mask[c] & bit) or (box_mask[b] & bit):
                    return 0
                row_mask[r] |= bit
                col_mask[c] |= bit
                box_mask[b] |= bit

    solutions = 0

    def backtrack(rem: List[Tuple[int, int]]) -> None:
        nonlocal solutions
        if solutions >= limit:
            return
        if not rem:
            solutions += 1
            return

        # MRV heuristic: choose cell with fewest valid candidates
        best_i = 0
        best_cands = 0x3FF
        best_count = 10
        for i, (r, c) in enumerate(rem):
            b = (r // 3) * 3 + (c // 3)
            avail = (~(row_mask[r] | col_mask[c] | box_mask[b])) & 0x3FE
            cnt = avail.bit_count()
            if cnt == 0:
                return
            if cnt < best_count:
                best_count = cnt
                best_cands = avail
                best_i = i
                if cnt == 1:
                    break

        r, c = rem[best_i]
        b = (r // 3) * 3 + (c // 3)
        next_rem = rem[:best_i] + rem[best_i + 1 :]
        cands = best_cands
        while cands and solutions < limit:
            lsb = cands & -cands
            cands ^= lsb
            row_mask[r] |= lsb
            col_mask[c] |= lsb
            box_mask[b] |= lsb
            backtrack(next_rem)
            row_mask[r] &= ~lsb
            col_mask[c] &= ~lsb
            box_mask[b] &= ~lsb

    backtrack(empties)
    return solutions


def generate_sudoku(
    difficulty: str = "medium",
    daily: bool = False,
    seed: Optional[Any] = None,
) -> Dict[str, Any]:
    diff = (difficulty or "medium").strip().lower()
    if diff not in _SUDOKU_CLUES:
        diff = "medium"
    target_clues = _SUDOKU_CLUES[diff]
    rng = _make_rng(seed=seed, daily_salt=f"sudoku:{diff}" if daily else None)

    solution = _solve_sudoku_random(rng)
    givens = [row[:] for row in solution]

    coords = [(r, c) for r in range(9) for c in range(9)]
    rng.shuffle(coords)
    clues_left = 81

    for r, c in coords:
        if clues_left <= target_clues:
            break
        saved = givens[r][c]
        if saved == 0:
            continue
        givens[r][c] = 0
        if _count_sudoku_solutions(givens, limit=2) == 1:
            clues_left -= 1
        else:
            givens[r][c] = saved

    title = (
        f"Daily {diff.title()} Sudoku ({date.today().isoformat()})"
        if daily
        else f"{diff.title()} Sudoku"
    )
    return {
        "difficulty": diff,
        "daily": bool(daily),
        "title": title,
        "clues_count": clues_left,
        "givens": givens,
        "solution": solution,
    }


def get_sudoku_hint(board: List[List[int]], solution: List[List[int]]) -> Optional[Dict[str, Any]]:
    """Find the cleanest next cell to reveal (prioritize wrong entries first, else naked singles)."""
    # 1. Prioritize wrong entries first so they never poison candidate sets for empty cells
    for r in range(9):
        for c in range(9):
            if board[r][c] != 0 and board[r][c] != solution[r][c]:
                return {
                    "row": r,
                    "col": c,
                    "value": int(solution[r][c]),
                    "reason": f"Row {r + 1}, Col {c + 1} currently has {board[r][c]}, but should be {solution[r][c]}.",
                }

    # 2. Scan empty cells (prefer naked singles)
    best_empty: Optional[Tuple[int, int, int, List[int]]] = None
    for r in range(9):
        for c in range(9):
            if board[r][c] == 0:
                row_vals = {board[r][cc] for cc in range(9) if board[r][cc] != 0}
                col_vals = {board[rr][c] for rr in range(9) if board[rr][c] != 0}
                br, bc = (r // 3) * 3, (c // 3) * 3
                box_vals = {
                    board[br + dr][bc + dc]
                    for dr in range(3)
                    for dc in range(3)
                    if board[br + dr][bc + dc] != 0
                }
                cands = [n for n in range(1, 10) if n not in (row_vals | col_vals | box_vals)]
                if best_empty is None or len(cands) < len(best_empty[3]):
                    best_empty = (r, c, len(cands), cands)

    if best_empty is None:
        return None

    r, c, cand_len, cands = best_empty
    val = int(solution[r][c])
    if cand_len == 1 and cands[0] == val:
        reason = f"Naked single at Row {r + 1}, Col {c + 1}: only {val} fits cleanly in this row, column, and 3×3 box."
    else:
        reason = f"Smart hint for Row {r + 1}, Col {c + 1}: place {val}."
    return {"row": r, "col": c, "value": val, "reason": reason}


# ==============================================================================
# 2. CROSSWORDS (MINI & QUICK + AI THEME BUILDER)
# ==============================================================================

_CROSSWORD_BANKS: List[Dict[str, Any]] = [
    {
        "title": "Cozy Night In",
        "theme": "Couch & Comfort",
        "entries": [
            ("COUCH", "Living room staple for two"),
            ("PILLOW", "Soft head rest on a sofa"),
            ("BLANKET", "Throw pulled over your knees"),
            ("POPCORN", "Buttered movie-night bowlful"),
            ("CINEMA", "Big-screen art form"),
            ("COCOA", "Hot chocolate mug"),
            ("CANDLE", "Wax light with a cozy scent"),
            ("PUZZLE", "Sunday brain teaser"),
            ("TEA", "Chamomile or Earl Grey"),
            ("MUG", "Handled ceramic cup"),
            ("LAMP", "Warm corner glow maker"),
            ("SOFA", "Cushioned living-room seat"),
            ("SNACK", "Between-meal bite"),
            ("MOVIE", "Feature film to stream"),
            ("GAMES", "Crosswords, cards, and Sudoku"),
            ("QUIZ", "Friendly trivia test"),
            ("CARDS", "52-piece tabletop deck"),
            ("COZY", "Snug and warm"),
            ("WARM", "Just above cool"),
            ("HOME", "Where the couch lives"),
            ("LAUGH", "Happy couch reaction"),
            ("WIN", "Take home the victory"),
        ],
    },
    {
        "title": "Coffeehouse Morning",
        "theme": "Cafe & Pastries",
        "entries": [
            ("LATTE", "Steamed milk espresso drink"),
            ("MOCHA", "Chocolate-kissed coffee"),
            ("ROAST", "Light, medium, or dark bean style"),
            ("CREAM", "Dairy swirl for black coffee"),
            ("SUGAR", "Sweet spoonful in a cup"),
            ("SCONE", "Crumbly triangle bakery treat"),
            ("BAGEL", "Boiled-and-baked ring bread"),
            ("TOAST", "Crispy breakfast slice"),
            ("HONEY", "Golden bee-made sweetener"),
            ("OAT", "Plant-milk choice for lattes"),
            ("BEAN", "Ground coffee seed"),
            ("BREW", "Steep or drip a fresh pot"),
            ("STEAM", "Milk-frothing vapor"),
            ("MUG", "Favorite morning vessel"),
            ("CUP", "Standard espresso measure"),
            ("CAFE", "Neighborhood espresso spot"),
            ("JAM", "Fruit spread on a biscuit"),
            ("TEA", "Steeped leaf beverage"),
            ("CHAI", "Spiced black tea latte"),
            ("ICED", "Chilled over cubes"),
            ("FOAM", "Silky cappuccino topper"),
            ("DONUT", "Glazed ring pastry"),
        ],
    },
    {
        "title": "Ballpark Summer",
        "theme": "Baseball & Stadiums",
        "entries": [
            ("PITCHER", "Mound starter or reliever"),
            ("HOMERUN", "Ball over the outfield wall"),
            ("INNING", "One ninth of a regulation game"),
            ("DIAMOND", "Four-base infield shape"),
            ("GLOVE", "Leather fielder's mitt"),
            ("CATCHER", "Masked plate defender"),
            ("BATTER", "Hitter in the box"),
            ("DOUBLE", "Two-bagger hit"),
            ("SINGLE", "Base knock to shallow outfield"),
            ("TRIPLE", "Rare three-base sprint"),
            ("BALL", "Wide pitch count increment"),
            ("STRIKE", "Called or swinging miss"),
            ("OUT", "Three per half-inning"),
            ("BASE", "First, second, third, or home"),
            ("RUN", "Crossed-plate score"),
            ("SLIDE", "Feet-first tag dodge"),
            ("BULLPEN", "Reliever warm-up zone"),
            ("DUGOUT", "Team bench below field level"),
            ("FOUL", "Ball outside the chalk line"),
            ("MITT", "First baseman's scoop"),
            ("PARK", "Fenway or PNC"),
            ("FAN", "Scorecard keeper in the stands"),
        ],
    },
    {
        "title": "Coastline Escape",
        "theme": "Travel & Beaches",
        "entries": [
            ("ISLAND", "Land surrounded by water"),
            ("OCEAN", "Vast saltwater expanse"),
            ("BEACH", "Sandy shoreline stretch"),
            ("HARBOR", "Sheltered boat anchorage"),
            ("FERRY", "Car-and-passenger sea shuttle"),
            ("COAST", "Where land meets sea"),
            ("SAND", "Warm grains between toes"),
            ("TIDE", "Moon-pulled water rise"),
            ("WAVE", "Breaking crest for surfers"),
            ("SHELL", "Tidepool spiral souvenir"),
            ("SAIL", "Wind-catching canvas"),
            ("BOAT", "Vessel for a bay cruise"),
            ("SUNSET", "Golden horizon finale"),
            ("MAP", "Folded route guide"),
            ("HOTEL", "Seaside room booking"),
            ("TRAIN", "Scenic rail ride"),
            ("PALM", "Tropical frond tree"),
            ("REEF", "Coral snorkeling spot"),
            ("GULL", "Coastal seabird"),
            ("PIER", "Wooden boardwalk into the bay"),
            ("PORT", "Cruise ship dock"),
            ("TRIP", "Weekend getaway"),
        ],
    },
    {
        "title": "Kitchen Table",
        "theme": "Cooking & Wine",
        "entries": [
            ("GARLIC", "Aromatic bulb in almost every pan"),
            ("OLIVE", "Mediterranean oil source"),
            ("PASTA", "Penne, rigatoni, or spaghetti"),
            ("BASIL", "Fragrant herb in pesto"),
            ("LEMON", "Bright citrus squeeze"),
            ("ONION", "Sauteed soup foundation"),
            ("SAUCE", "Simmered tomato topping"),
            ("ROAST", "High-heat oven method"),
            ("BREAD", "Crusty loaf for dipping"),
            ("SALT", "Essential seasoning pinch"),
            ("HERB", "Thyme, rosemary, or sage"),
            ("WINE", "Pinot noir or chardonnay"),
            ("PAN", "Cast-iron skillet"),
            ("OVEN", "425-degree baker"),
            ("CHEF", "Kitchen boss"),
            ("SOUP", "Ladled comfort bowl"),
            ("TART", "Fruit-filled pastry shell"),
            ("CAKE", "Birthday dessert centerpiece"),
            ("PIE", "Lattice-topped slice"),
            ("SIMMER", "Gentle bubble below a boil"),
            ("BROTH", "Savory soup base"),
            ("GLAZE", "Glossy sweet-or-savory coat"),
        ],
    },
    {
        "title": "Night Sky & Science",
        "theme": "Space & Discovery",
        "entries": [
            ("PLANET", "Orbiting world like Mars"),
            ("GALAXY", "Milky Way, for example"),
            ("COMET", "Icy visitor with a glowing tail"),
            ("ORBIT", "Curved gravitational path"),
            ("SOLAR", "Relating to our Sun"),
            ("LUNAR", "Relating to the Moon"),
            ("STAR", "Distant fusion sphere"),
            ("MARS", "The Red Planet"),
            ("VENUS", "Brightest evening planet"),
            ("MOON", "Tidal night-sky neighbor"),
            ("ATOM", "Tiny chemical building block"),
            ("LASER", "Focused beam of light"),
            ("ROVER", "Six-wheeled Mars explorer"),
            ("PULSE", "Repeating signal beat"),
            ("PRISM", "Glass that splits a rainbow"),
            ("NOVA", "Suddenly brightening star"),
            ("ION", "Charged particle"),
            ("RING", "Saturn's icy halo"),
            ("SKY", "Stargazer's dome"),
            ("SUN", "Center of our system"),
            ("DATA", "Observed measurements"),
            ("LAB", "Where experiments happen"),
        ],
    },
    {
        "title": "Weekend Cinema",
        "theme": "Film & Music",
        "entries": [
            ("DIRECTOR", "Filmmaker behind the camera"),
            ("TRAILER", "Two-minute movie preview"),
            ("CAMERA", "Lens capturing 24 frames per second"),
            ("SCREEN", "Where the credits roll"),
            ("ACTOR", "Stage or film performer"),
            ("SCENE", "Single dramatic sequence"),
            ("SCRIPT", "Written dialogue pages"),
            ("SCORE", "Original orchestral soundtrack"),
            ("DRAMA", "Character-driven genre"),
            ("COMEDY", "Genre built for laughs"),
            ("INDIE", "Small-studio production"),
            ("MUSIC", "Melody and rhythm"),
            ("SONG", "Three-minute radio track"),
            ("ALBUM", "Vinyl LP collection"),
            ("PIANO", "88-key instrument"),
            ("GUITAR", "Six-stringed strummer"),
            ("JAZZ", "Improvised brass-and-bass sound"),
            ("OPERA", "Sung theatrical story"),
            ("REEL", "Classic film spool"),
            ("CAST", "Ensemble of stars"),
            ("PLOT", "Storyline twists and turns"),
            ("HERO", "Lead protagonist"),
        ],
    },
    {
        "title": "National Parks",
        "theme": "Trails & Outdoors",
        "entries": [
            ("TRAIL", "Marked hiking path"),
            ("CANYON", "Deep river-carved gorge"),
            ("SUMMIT", "Mountain's highest point"),
            ("GLACIER", "Slow-moving ancient ice sheet"),
            ("FOREST", "Dense canopy of pines"),
            ("VALLEY", "Lowland between ridges"),
            ("GEYSER", "Yellowstone steam gusher"),
            ("MEADOW", "Wildflower alpine clearing"),
            ("RIDGE", "Narrow mountain crest"),
            ("RIVER", "Rapids-filled waterway"),
            ("LAKE", "Glacial mirror pool"),
            ("PINE", "Needle-bearing evergreen"),
            ("ELK", "Antlered park resident"),
            ("BEAR", "Grizzly or black wildlife"),
            ("CAMP", "Pitch-a-tent clearing"),
            ("TENT", "Nylon backcountry shelter"),
            ("HIKE", "Day walk with boots"),
            ("ROCK", "Granite cliff face"),
            ("PACK", "Strapped day bag"),
            ("PEAK", "Sharp mountain top"),
            ("DEER", "Quiet woodland grazer"),
            ("OAK", "Acorn-dropping hardwood"),
        ],
    },
]


def _try_build_crossword_with_anchor(
    clean_entries: List[Tuple[str, str]],
    grid_size: int,
    anchor_idx: int,
    max_words: int,
) -> Tuple[List[List[str]], List[Dict[str, Any]]]:
    canvas = [["#"] * grid_size for _ in range(grid_size)]
    placed: List[Dict[str, Any]] = []  # {word, clue, row, col, dir}

    first_word, first_clue = clean_entries[anchor_idx]
    r0 = grid_size // 2
    c0 = max(0, (grid_size - len(first_word)) // 2)
    for i, ch in enumerate(first_word):
        canvas[r0][c0 + i] = ch
    placed.append({"word": first_word, "clue": first_clue, "row": r0, "col": c0, "dir": "A"})

    remaining = [e for i, e in enumerate(clean_entries) if i != anchor_idx]

    def can_place(word: str, r: int, c: int, d: str) -> int:
        L = len(word)
        dr, dc = (0, 1) if d == "A" else (1, 0)
        pr, pc = (1, 0) if d == "A" else (0, 1)

        if r < 0 or c < 0:
            return -1
        end_r = r + (L - 1) * dr
        end_c = c + (L - 1) * dc
        if end_r >= grid_size or end_c >= grid_size:
            return -1

        # Must have clear caps before & after word
        br, bc = r - dr, c - dc
        if 0 <= br < grid_size and 0 <= bc < grid_size and canvas[br][bc] != "#":
            return -1
        ar, ac = r + L * dr, c + L * dc
        if 0 <= ar < grid_size and 0 <= ac < grid_size and canvas[ar][ac] != "#":
            return -1

        crossings = 0
        prev_was_filled = False
        for i, ch in enumerate(word):
            rr = r + i * dr
            cc = c + i * dc
            cur = canvas[rr][cc]
            if cur == "#":
                prev_was_filled = False
                # Parallel isolation check: perpendicular neighbors cannot be occupied
                for sign in (-1, 1):
                    nr, nc = rr + sign * pr, cc + sign * pc
                    if 0 <= nr < grid_size and 0 <= nc < grid_size and canvas[nr][nc] != "#":
                        return -1
            else:
                if cur != ch:
                    return -1
                # Prevent collinear/adjacent same-direction overlap with an existing word
                if prev_was_filled:
                    return -1
                prev_was_filled = True
                crossings += 1

        if crossings == 0:
            return -1
        return crossings

    # Iteratively place intersecting words across multiple passes
    for _pass in range(7):
        progressed = False
        next_remaining: List[Tuple[str, str]] = []
        for word, clue in remaining:
            if len(placed) >= max_words:
                next_remaining.append((word, clue))
                continue

            best_score = -1
            best_pos: Optional[Tuple[int, int, str]] = None

            # Find all candidate crossings against current placed letters
            for pr_item in placed:
                target_dir = "D" if pr_item["dir"] == "A" else "A"
                pw = pr_item["word"]
                p_dr, p_dc = (0, 1) if pr_item["dir"] == "A" else (1, 0)
                t_dr, t_dc = (0, 1) if target_dir == "A" else (1, 0)

                for pi, pch in enumerate(pw):
                    pr = pr_item["row"] + pi * p_dr
                    pc = pr_item["col"] + pi * p_dc
                    for wi, wch in enumerate(word):
                        if wch != pch:
                            continue
                        cand_r = pr - wi * t_dr
                        cand_c = pc - wi * t_dc
                        cr = can_place(word, cand_r, cand_c, target_dir)
                        if cr > best_score:
                            best_score = cr
                            best_pos = (cand_r, cand_c, target_dir)

            if best_pos is not None:
                br, bc, bd = best_pos
                dr, dc = (0, 1) if bd == "A" else (1, 0)
                for i, ch in enumerate(word):
                    canvas[br + i * dr][bc + i * dc] = ch
                placed.append({"word": word, "clue": clue, "row": br, "col": bc, "dir": bd})
                progressed = True
            else:
                next_remaining.append((word, clue))
        remaining = next_remaining
        if not progressed or len(placed) >= max_words:
            break

    return canvas, placed


def build_crossword_from_clue_list(
    title: str,
    theme: str,
    entries: List[Tuple[str, str]],
    grid_size: int = 9,
    size_label: str = "quick",
    max_words: Optional[int] = None,
) -> Dict[str, Any]:
    """Place intersecting words onto a clean numbered grid and verify every run has a clue."""
    cleaned: List[Tuple[str, str]] = []
    seen_words: set[str] = set()
    for raw_w, raw_c in entries:
        w = "".join(ch for ch in str(raw_w or "").upper() if "A" <= ch <= "Z")
        c = str(raw_c or "").strip()
        if 3 <= len(w) <= grid_size and w not in seen_words and c:
            seen_words.add(w)
            cleaned.append((w, c))

    if not cleaned:
        raise ValueError("No valid crossword entries fit within grid bounds.")

    word_cap = max_words or (7 if size_label == "mini" else 13)
    clue_lookup = {w: c for w, c in cleaned}

    best_canvas: Optional[List[List[str]]] = None
    best_placed: List[Dict[str, Any]] = []
    # Try multiple seed anchors to maximize intersecting density
    for anchor_idx in range(min(6, len(cleaned))):
        canvas, placed = _try_build_crossword_with_anchor(cleaned, grid_size, anchor_idx, word_cap)
        has_across = any(p["dir"] == "A" for p in placed)
        has_down = any(p["dir"] == "D" for p in placed)
        score = len(placed) * 10 + (5 if (has_across and has_down) else 0)
        best_score = len(best_placed) * 10 + (
            5 if (any(p["dir"] == "A" for p in best_placed) and any(p["dir"] == "D" for p in best_placed)) else 0
        )
        if best_canvas is None or score > best_score:
            best_canvas = canvas
            best_placed = placed

    assert best_canvas is not None

    # Trim outer all-# rows & columns
    used_rows = [r for r in range(grid_size) if any(best_canvas[r][c] != "#" for c in range(grid_size))]
    used_cols = [c for c in range(grid_size) if any(best_canvas[r][c] != "#" for r in range(grid_size))]
    r_min, r_max = min(used_rows), max(used_rows)
    c_min, c_max = min(used_cols), max(used_cols)

    solution_grid = [
        [best_canvas[r][c] for c in range(c_min, c_max + 1)]
        for r in range(r_min, r_max + 1)
    ]
    rows = len(solution_grid)
    cols = len(solution_grid[0])

    # Auto-number every start of an Across or Down run (>=2 letters)
    numbers = [[0] * cols for _ in range(rows)]
    across_clues: List[Dict[str, Any]] = []
    down_clues: List[Dict[str, Any]] = []
    next_num = 1

    for r in range(rows):
        for c in range(cols):
            if solution_grid[r][c] == "#":
                continue
            starts_across = (c == 0 or solution_grid[r][c - 1] == "#") and (
                c + 1 < cols and solution_grid[r][c + 1] != "#"
            )
            starts_down = (r == 0 or solution_grid[r - 1][c] == "#") and (
                r + 1 < rows and solution_grid[r + 1][c] != "#"
            )
            if not (starts_across or starts_down):
                continue

            num = next_num
            numbers[r][c] = num
            next_num += 1

            if starts_across:
                chars: List[str] = []
                cc = c
                while cc < cols and solution_grid[r][cc] != "#":
                    chars.append(solution_grid[r][cc])
                    cc += 1
                ans = "".join(chars)
                across_clues.append(
                    {
                        "number": num,
                        "direction": "across",
                        "row": r,
                        "col": c,
                        "length": len(ans),
                        "answer": ans,
                        "clue": clue_lookup.get(ans, f"Word matching {len(ans)} letters"),
                    }
                )

            if starts_down:
                chars = []
                rr = r
                while rr < rows and solution_grid[rr][c] != "#":
                    chars.append(solution_grid[rr][c])
                    rr += 1
                ans = "".join(chars)
                down_clues.append(
                    {
                        "number": num,
                        "direction": "down",
                        "row": r,
                        "col": c,
                        "length": len(ans),
                        "answer": ans,
                        "clue": clue_lookup.get(ans, f"Word matching {len(ans)} letters"),
                    }
                )

    return {
        "title": title,
        "theme": theme,
        "size": size_label,
        "rows": rows,
        "cols": cols,
        "solution": solution_grid,
        "numbers": numbers,
        "clues": {
            "across": across_clues,
            "down": down_clues,
        },
    }


CROSSWORD_SIZE_SPECS: Dict[str, Dict[str, Any]] = {
    "mini": {"grid_dim": 7, "max_words": 7, "label": "Mini"},
    "midi": {"grid_dim": 9, "max_words": 11, "label": "Midi"},
    "quick": {"grid_dim": 11, "max_words": 15, "label": "Quick"},
    "standard": {"grid_dim": 13, "max_words": 21, "label": "Standard"},
    "sunday": {"grid_dim": 15, "max_words": 28, "label": "Sunday"},
}

_GENERAL_CROSSWORD_FILLER: List[Tuple[str, str]] = [
    ("ERA", "Distinct historical period"),
    ("ORE", "Mineral-bearing rock"),
    ("ARC", "Curved geometric path"),
    ("ART", "Gallery masterpiece"),
    ("APE", "Tailless primate"),
    ("ATE", "Grabbed a bite"),
    ("EAR", "Organ of hearing"),
    ("EAT", "Have dinner"),
    ("OAT", "Porridge grain"),
    ("OIL", "Cooking or canvas medium"),
    ("ONE", "Single unit"),
    ("ARE", "Plural present of be"),
    ("ERR", "Make a slip"),
    ("EVE", "Night before a holiday"),
    ("ICE", "Frozen water"),
    ("INK", "Fountain pen fluid"),
    ("INN", "Cozy wayside lodge"),
    ("IRE", "Sudden anger"),
    ("URN", "Decorative pedestal vase"),
    ("USE", "Put into service"),
    ("AGE", "Number of candles on a cake"),
    ("AIR", "Breathable atmosphere"),
    ("ALE", "Pub pint"),
    ("ANT", "Picnic-crashing insect"),
    ("ARM", "Sleeve occupant"),
    ("ASH", "Fireplace residue"),
    ("AWE", "Breathless wonder"),
    ("AXE", "Woodchopper's tool"),
    ("RAY", "Sunbeam or manta"),
    ("RED", "Stop-sign hue"),
    ("RIM", "Basketball hoop ring"),
    ("ROW", "Tier of theater seats"),
    ("SEA", "Salty expanse"),
    ("SET", "Tennis match group"),
    ("SIP", "Tiny taste"),
    ("TEN", "Perfect gymnastics score"),
    ("TIE", "Deadlocked final score"),
    ("TOE", "Foot digit"),
    ("TON", "Two thousand pounds"),
    ("TOP", "Spinning toy or shirt"),
    ("TOW", "Pull along behind"),
    ("NET", "Volleyball divider"),
    ("NOD", "Silent yes"),
    ("NOR", "Neither partner"),
    ("NOW", "This very moment"),
    ("AREA", "Neighborhood or floor space"),
    ("ARIA", "Solo opera showcase"),
    ("ECHO", "Canyon sound bounce"),
    ("EDGE", "Outer boundary"),
    ("HERO", "Protagonist saving the day"),
    ("IDEA", "Sudden brainstorm spark"),
    ("ISLE", "Small ocean getaway"),
    ("ITEM", "Checklist line"),
    ("LANE", "Bowling alley strip"),
    ("LINE", "Scripted actor sentence"),
    ("NOTE", "Brief written reminder"),
    ("OPAL", "Iridescent October birthstone"),
    ("ORCA", "Black-and-white ocean hunter"),
    ("PACE", "Steady walking speed"),
    ("RATE", "Speed or evaluation"),
    ("READ", "Page through a novel"),
    ("REST", "Take a breather"),
    ("SIDE", "Triangle border"),
    ("SITE", "Web destination or location"),
    ("TALE", "Bedtime story"),
    ("TIME", "Clock readout"),
    ("TONE", "Vocal inflection"),
    ("TRUE", "Verified as fact"),
    ("TUNE", "Catchy hummed melody"),
    ("EASE", "Effortless comfort"),
    ("EAST", "Sunrise compass point"),
    ("ELSE", "If not that"),
    ("EPIC", "Grand sweeping saga"),
    ("EVEN", "Divisible by two"),
    ("EVER", "At any time"),
    ("ABLE", "Skilled and capable"),
    ("ACRE", "Farm land measure"),
    ("ALOE", "Soothing succulent gel"),
    ("AMID", "Surrounded by"),
    ("ANEW", "Starting fresh again"),
    ("NEAR", "Just around the corner"),
    ("NEAT", "Tidy and crisp"),
    ("NEST", "Twigged bird home"),
    ("NOON", "Twelve o'clock sharp"),
]


_HARD_CROSSWORD_VOCAB: List[Tuple[str, str]] = [
    ("SOMMELIER", "Dining-room wine steward"),
    ("LABYRINTH", "Intricate mythological maze"),
    ("SOLSTICE", "Longest or shortest day of the year"),
    ("EQUINOX", "Day-and-night-equal calendar point"),
    ("NOCTURNE", "Dreamy evening piano composition"),
    ("OVERTURE", "Orchestral curtain-raiser"),
    ("CRESCENDO", "Gradual swell in musical volume"),
    ("MONOLITH", "Single towering stone slab"),
    ("PENINSULA", "Water-flanked land projection"),
    ("CATAMARAN", "Twin-hulled sailboat"),
    ("TIRAMISU", "Espresso-soaked Italian dessert"),
    ("BARISTA", "Espresso-pulling counter pro"),
    ("PARALLAX", "Apparent shift from a changing viewpoint"),
    ("SYMPHONY", "Multi-movement orchestral work"),
    ("PINNACLE", "Crowning mountain or career peak"),
    ("APOGEE", "Orbit's farthest Earth point"),
    ("NEBULA", "Interstellar stellar nursery cloud"),
    ("QUASAR", "Ultra-bright distant galactic core"),
    ("ARCHIPELAGO", "Chain of clustered islands"),
    ("ALBATROSS", "Wide-winged wandering seabird"),
    ("OBSIDIAN", "Glassy black volcanic rock"),
    ("VERDANT", "Lush and leafy green"),
    ("SERENADE", "Courting evening song"),
    ("CASCADE", "Stepped waterfall tumble"),
    ("HORIZON", "Distant sky-meets-earth line"),
    ("MARINER", "Open-ocean voyager"),
    ("EMERALD", "Rich green beryl gemstone"),
    ("COMPASS", "Magnetic direction finder"),
    ("VELVET", "Plush woven evening fabric"),
    ("ESPRESSO", "Pressurized shot behind a crema top"),
]


def pick_crossword_starter_cells(puzzle: Dict[str, Any], rng: random.Random) -> List[List[int]]:
    """Select ~22% anchor letters for Easy crosswords while leaving >=1 blank in every clue."""
    sol = puzzle["solution"]
    rows = int(puzzle["rows"])
    cols = int(puzzle["cols"])
    playable = [(r, c) for r in range(rows) for c in range(cols) if sol[r][c] != "#"]
    if len(playable) < 6:
        return []

    clue_len: Dict[str, int] = {}
    cell_clues: Dict[Tuple[int, int], List[str]] = {}
    for dir_key in ("across", "down"):
        for cl in (puzzle.get("clues") or {}).get(dir_key) or []:
            ckey = f"{cl['number']}-{dir_key}"
            L = int(cl["length"])
            clue_len[ckey] = L
            dr, dc = (0, 1) if dir_key == "across" else (1, 0)
            for i in range(L):
                pt = (int(cl["row"]) + i * dr, int(cl["col"]) + i * dc)
                cell_clues.setdefault(pt, []).append(ckey)

    target = max(2, round(len(playable) * 0.22))
    rng.shuffle(playable)
    chosen_counts: Dict[str, int] = {}
    picked: List[List[int]] = []

    for r, c in playable:
        if len(picked) >= target:
            break
        ckeys = cell_clues.get((r, c), [])
        # Keep at least 1 blank cell in every clue
        if all(chosen_counts.get(k, 0) + 1 < clue_len[k] for k in ckeys):
            for k in ckeys:
                chosen_counts[k] = chosen_counts.get(k, 0) + 1
            picked.append([r, c])

    return picked


def list_crossword_themes() -> List[Dict[str, Any]]:
    return [
        {
            "index": idx,
            "title": bank["title"],
            "theme": bank["theme"],
            "word_count": len(bank["entries"]),
        }
        for idx, bank in enumerate(_CROSSWORD_BANKS)
    ]


def encode_image_to_data_url(raw_bytes: bytes, max_dim: int = 720) -> Tuple[str, bytes, str]:
    """Normalize any image bytes into a compact RGB JPEG + data URL for two-device room sync."""
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(raw_bytes)) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode != "RGB":
            img = img.convert("RGB")
        img.thumbnail((max_dim, max_dim))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=82, optimize=True)
        jpeg_bytes = buf.getvalue()
    b64 = base64.b64encode(jpeg_bytes).decode("ascii")
    return f"data:image/jpeg;base64,{b64}", jpeg_bytes, "image/jpeg"


def fetch_wikipedia_topic_image(query: str) -> Optional[Dict[str, str]]:
    """Fetch a topic thumbnail from Wikipedia pageimages API and encode as a JPEG data URL."""
    clean_q = (query or "").strip()
    if not clean_q:
        return None
    headers = {"User-Agent": "Credenza/1.0 (https://github.com/dkokoska/credenza)"}
    try:
        resp = requests.get(
            "https://en.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "generator": "search",
                "gsrsearch": clean_q,
                "gsrlimit": 5,
                "prop": "pageimages",
                "pithumbsize": 720,
                "format": "json",
            },
            headers=headers,
            timeout=8,
        )
        if resp.status_code != 200:
            return None
        pages = ((resp.json() or {}).get("query") or {}).get("pages") or {}
        if not isinstance(pages, dict) or not pages:
            return None
        sorted_pages = sorted(pages.values(), key=lambda p: int(p.get("index", 999)))
        for p in sorted_pages:
            thumb_url = str(((p.get("thumbnail") or {}).get("source")) or "").strip()
            if not thumb_url:
                continue
            img_resp = requests.get(thumb_url, headers=headers, timeout=8)
            if img_resp.status_code != 200 or not img_resp.content:
                continue
            data_url, _, _ = encode_image_to_data_url(img_resp.content, max_dim=720)
            return {
                "data_url": data_url,
                "caption": str(p.get("title") or clean_q),
                "source": "wikipedia",
            }
    except Exception:
        return None
    return None


CURATED_PICTURE_PACKS: List[Dict[str, Any]] = [
    {
        "title": "Genius & Relativity",
        "theme": "Science",
        "picture_query": "Albert Einstein",
        "hint": "Albert Einstein photo + Physics & Science clues",
        "entries": [
            ("EINSTEIN", "📷 Nobel physicist pictured here"),
            ("ALBERT", "📷 First name of the scientist pictured"),
            ("PHYSICS", "📷 His revolutionary scientific field"),
            ("ATOM", "Fundamental chemical unit"),
            ("PROTON", "Positively charged nucleus particle"),
            ("PHOTON", "Quantum packet of light"),
            ("ENERGY", "Equals mc² in his famous equation"),
            ("GRAVITY", "Curved-spacetime force he explained"),
            ("PRISM", "Glass that refracts light beams"),
            ("LASER", "Stimulated-emission light beam"),
            ("ORBIT", "Curved planetary trajectory"),
            ("NOVA", "Exploding bright star"),
            ("QUARK", "Subatomic elementary particle"),
            ("LAB", "Where experiments run"),
            ("MASS", "The 'm' in E = mc²"),
            ("TIME", "Space-___ continuum"),
            ("LIGHT", "Speed 'c' in a vacuum"),
            ("STAR", "Fusion powerhouse"),
            ("STAR", "Cosmic fusion sphere"),
            ("ION", "Electrically charged atom"),
        ],
    },
    {
        "title": "City of Light",
        "theme": "Paris & Landmarks",
        "picture_query": "Eiffel Tower",
        "hint": "Eiffel Tower photo + Paris & French culture",
        "entries": [
            ("EIFFEL", "📷 Iron lattice icon pictured here"),
            ("PARIS", "📷 Capital city of the landmark above"),
            ("TOWER", "📷 Tall Champ de Mars structure"),
            ("SEINE", "River winding past Notre-Dame"),
            ("LOUVRE", "Glass-pyramid art museum"),
            ("CAFE", "Sidewalk espresso hangout"),
            ("CREPE", "Folded French street-cart treat"),
            ("METRO", "Subterranean Paris transit"),
            ("BISTRO", "Cozy neighborhood dining room"),
            ("BERET", "Soft round French cap"),
            ("ART", "Montmartre canvas pursuit"),
            ("ARC", "___ de Triomphe"),
            ("WINE", "Bordeaux or Burgundy glass"),
            ("BRIE", "Creamy soft French cheese"),
            ("RIVER", "Flowing waterway"),
            ("ARCH", "Curved monument span"),
            ("CITY", "Urban metropolis"),
            ("MAP", "Sightseer's pocket foldout"),
        ],
    },
    {
        "title": "Green Monster Classics",
        "theme": "Baseball & Ballparks",
        "picture_query": "Fenway Park",
        "hint": "Fenway Park photo + Red Sox & MLB lore",
        "entries": [
            ("FENWAY", "📷 Historic 1912 ballpark pictured above"),
            ("BOSTON", "📷 City cheering inside this stadium"),
            ("WALL", "📷 Towering left-field barrier"),
            ("GREEN", "📷 Color of the Monster shown"),
            ("RED", "Boston's ___ Sox"),
            ("INNING", "Three-out baseball frame"),
            ("GLOVE", "Outfielder's leather catch gear"),
            ("PITCH", "Fastball, slider, or curve"),
            ("BATTER", "Slugger stepping to the plate"),
            ("BASE", "First, second, or third bag"),
            ("RUN", "Crossed-home-plate tally"),
            ("OUT", "Recorded defensive stop"),
            ("MITT", "Catcher's padded pocket"),
            ("FAN", "Seat-holder with a scorecard"),
            ("HIT", "Clean knock into the outfield"),
            ("PARK", "Classic ballfield"),
            ("BALL", "Wide pitch"),
            ("WIN", "Box-score W"),
        ],
    },
    {
        "title": "Renaissance Smile",
        "theme": "Fine Art & Museums",
        "picture_query": "Mona Lisa",
        "hint": "Mona Lisa photo + Art history & studio clues",
        "entries": [
            ("MONA", "📷 First word of this portrait's title"),
            ("LISA", "📷 Enigmatic sitter pictured above"),
            ("DAVINCI", "📷 Renaissance master behind the brush"),
            ("ITALY", "Homeland of the Renaissance"),
            ("CANVAS", "Stretched linen painting surface"),
            ("OIL", "📷 Rich pigment medium used here"),
            ("FRAME", "Gilded gallery border"),
            ("MUSEUM", "Where masterworks hang"),
            ("ARTIST", "Painter or sculptor"),
            ("BRUSH", "Bristled stroke tool"),
            ("PORTRAIT", "Likeness of a person"),
            ("SMILE", "Famous subtle expression above"),
            ("GALLERY", "Exhibition wing"),
            ("PAINT", "Palette pigment"),
            ("LOUVRE", "Paris home of this work"),
            ("INK", "Sketching pen fluid"),
            ("HUE", "Color tint"),
            ("ART", "Visual masterpiece"),
        ],
    },
    {
        "title": "One Giant Leap",
        "theme": "Space Exploration",
        "picture_query": "Buzz Aldrin Moon",
        "hint": "Apollo Moonwalk photo + NASA & Space clues",
        "entries": [
            ("APOLLO", "📷 1969 lunar program pictured"),
            ("LUNAR", "📷 Relating to the dusty surface shown"),
            ("MOON", "📷 Celestial landing site here"),
            ("EAGLE", "Name of the historic lander"),
            ("NASA", "Space agency behind the mission"),
            ("ORBIT", "Circling gravity path"),
            ("ROCKET", "Saturn V launch vehicle"),
            ("CRATER", "Meteor-carved surface bowl"),
            ("SUIT", "📷 Pressurized gear worn in the photo"),
            ("STAR", "Distant sun"),
            ("MARS", "Next red destination"),
            ("COMET", "Icy solar-system traveler"),
            ("CREW", "Commander and pilots"),
            ("ROVER", "Wheeled surface explorer"),
            ("LAND", "Touch down softly"),
            ("DUST", "Fine gray regolith"),
            ("SKY", "Above the atmosphere"),
            ("LEAP", "One giant ___ for mankind"),
        ],
    },
    {
        "title": "Wood-Fired Classics",
        "theme": "Cooking & Italian Food",
        "picture_query": "Neapolitan pizza",
        "hint": "Neapolitan pizza photo + Kitchen & Italian clues",
        "entries": [
            ("PIZZA", "📷 Blistered crust dish pictured"),
            ("NAPLES", "📷 Italian birthplace of the slice above"),
            ("BASIL", "📷 Fresh green leaf topping shown"),
            ("OVEN", "📷 Blazing wood-fired baker"),
            ("TOMATO", "Red sauce base"),
            ("DOUGH", "Hand-stretched yeast base"),
            ("CRUST", "Charred outer rim"),
            ("OLIVE", "Pressed Mediterranean oil"),
            ("PASTA", "Penne or rigatoni companion"),
            ("GARLIC", "Savory pantry clove"),
            ("HERB", "Oregano or thyme"),
            ("SALT", "Pinch in the dough"),
            ("CHEF", "Pizzaiolo in the kitchen"),
            ("SLICE", "Cut triangle portion"),
            ("HEAT", "900-degree oven blast"),
            ("PAN", "Skillet on the stove"),
            ("WINE", "Chianti dinner pour"),
            ("EAT", "Dig right in"),
        ],
    },
]


def list_picture_packs() -> List[Dict[str, Any]]:
    return [
        {
            "index": idx,
            "title": p["title"],
            "theme": p["theme"],
            "picture_query": p["picture_query"],
            "hint": p["hint"],
        }
        for idx, p in enumerate(CURATED_PICTURE_PACKS)
    ]


def _order_entries_for_difficulty(
    entries: List[Tuple[str, str]],
    clean_diff: str,
    grid_dim: int,
    rng: random.Random,
) -> List[Tuple[str, str]]:
    ordered = list(entries)
    if clean_diff == "easy":
        ordered.sort(key=lambda item: (len(item[0]) > 6, len(item[0])))
    elif clean_diff == "hard":
        hard_bonus = [e for e in _HARD_CROSSWORD_VOCAB if len(e[0]) <= grid_dim]
        rng.shuffle(hard_bonus)
        ordered.sort(key=lambda item: -len(item[0]))
        ordered = ordered[:10] + hard_bonus[:8] + ordered[10:]
    else:
        ordered.sort(key=lambda item: -len(item[0]))
    return ordered


def generate_picture_crossword(
    pack_index: int = 0,
    size: str = "midi",
    difficulty: str = "medium",
    seed: Optional[Any] = None,
) -> Dict[str, Any]:
    raw_size = (size or "midi").strip().lower()
    clean_size = raw_size if raw_size in CROSSWORD_SIZE_SPECS else "midi"
    spec = CROSSWORD_SIZE_SPECS[clean_size]
    grid_dim = int(spec["grid_dim"])
    max_words = int(spec["max_words"])
    size_label = str(spec["label"])

    raw_diff = (difficulty or "medium").strip().lower()
    clean_diff = raw_diff if raw_diff in ("easy", "medium", "hard") else "medium"
    rng = _make_rng(seed=seed)

    pack = CURATED_PICTURE_PACKS[int(pack_index) % len(CURATED_PICTURE_PACKS)]
    # Keep photo-specific clues prioritized at the top
    pic_entries = [e for e in pack["entries"] if "📷" in e[1] and len(e[0]) <= grid_dim]
    other_entries = [e for e in pack["entries"] if e not in pic_entries]
    other_ordered = _order_entries_for_difficulty(other_entries, clean_diff, grid_dim, rng)
    combined = pic_entries + other_ordered
    if clean_size in ("midi", "quick", "standard", "sunday"):
        filler = list(_GENERAL_CROSSWORD_FILLER)
        rng.shuffle(filler)
        combined.extend(filler)

    title = f"📷 {pack['title']} ({size_label} · {clean_diff.title()})"
    puzzle = build_crossword_from_clue_list(
        title=title,
        theme=pack["theme"],
        entries=combined,
        grid_size=grid_dim,
        size_label=clean_size,
        max_words=max_words,
    )
    puzzle["difficulty"] = clean_diff
    puzzle["starter_cells"] = pick_crossword_starter_cells(puzzle, rng) if clean_diff == "easy" else []
    puzzle["picture_pack_index"] = int(pack_index) % len(CURATED_PICTURE_PACKS)
    puzzle["image_subject"] = pack["theme"]
    puzzle["hide_caption_until_solved"] = True

    fetched = fetch_wikipedia_topic_image(pack["picture_query"])
    if fetched:
        puzzle["image_data_url"] = fetched["data_url"]
        puzzle["image_caption"] = fetched["caption"]
    else:
        puzzle["image_data_url"] = None
        puzzle["image_caption"] = pack["picture_query"]
        puzzle["title"] = str(puzzle.get("title") or "").replace("📷 ", "").strip()
        for dir_key in ("across", "down"):
            for item in (puzzle.get("clues") or {}).get(dir_key) or []:
                item["clue"] = str(item.get("clue") or "").replace("📷 ", "").strip()

    return puzzle


def generate_crossword(
    size: str = "mini",
    pack_index: Optional[int] = None,
    daily: bool = False,
    seed: Optional[Any] = None,
    difficulty: str = "medium",
) -> Dict[str, Any]:
    raw_size = (size or "mini").strip().lower()
    clean_size = raw_size if raw_size in CROSSWORD_SIZE_SPECS else "mini"
    spec = CROSSWORD_SIZE_SPECS[clean_size]
    grid_dim = int(spec["grid_dim"])
    max_words = int(spec["max_words"])
    size_label = str(spec["label"])

    raw_diff = (difficulty or "medium").strip().lower()
    clean_diff = raw_diff if raw_diff in ("easy", "medium", "hard") else "medium"

    rng = _make_rng(
        seed=seed,
        daily_salt=f"crossword:{clean_size}:{clean_diff}" if daily else None,
    )
    if pack_index is not None:
        idx = int(pack_index) % len(_CROSSWORD_BANKS)
    else:
        idx = rng.randrange(len(_CROSSWORD_BANKS))

    bank = _CROSSWORD_BANKS[idx]
    entries = list(bank["entries"])
    if seed is None and pack_index is None and not daily:
        rng.shuffle(entries)
    elif daily:
        rng.shuffle(entries)

    if clean_diff == "easy":
        # Shorter approachable words first
        entries.sort(key=lambda item: (len(item[0]) > 6, len(item[0])))
    elif clean_diff == "hard":
        hard_bonus = [e for e in _HARD_CROSSWORD_VOCAB if len(e[0]) <= grid_dim]
        rng.shuffle(hard_bonus)
        entries.sort(key=lambda item: -len(item[0]))
        entries = entries[:10] + hard_bonus[:8] + entries[10:]
    else:
        entries.sort(key=lambda item: -len(item[0]))

    if clean_size in ("midi", "quick", "standard", "sunday"):
        filler = list(_GENERAL_CROSSWORD_FILLER)
        rng.shuffle(filler)
        entries.extend(filler)

    title = f"{bank['title']} ({size_label} · {clean_diff.title()})"
    if daily:
        title = f"Daily {size_label} — {bank['title']}"

    puzzle = build_crossword_from_clue_list(
        title=title,
        theme=bank["theme"],
        entries=entries,
        grid_size=grid_dim,
        size_label=clean_size,
        max_words=max_words,
    )
    puzzle["difficulty"] = clean_diff
    puzzle["starter_cells"] = pick_crossword_starter_cells(puzzle, rng) if clean_diff == "easy" else []
    return puzzle


# ==============================================================================
# 3. WORDLE
# ==============================================================================

WORDLE_ANSWERS: List[str] = [
    "ABOUT", "ABOVE", "ACTOR", "ACUTE", "ADMIT", "ADOPT", "ADULT", "AFTER", "AGAIN", "AGENT",
    "AGREE", "AHEAD", "ALARM", "ALBUM", "ALERT", "ALIKE", "ALIVE", "ALLOW", "ALONE", "ALONG",
    "ALTER", "AMBER", "AMONG", "ANGEL", "ANGER", "ANGLE", "ANGRY", "APPLE", "APPLY", "ARENA",
    "ARGUE", "ARISE", "ARRAY", "ASIDE", "ASSET", "AUDIO", "AUDIT", "AVOID", "AWARD", "AWARE",
    "BADGE", "BAKER", "BASIS", "BEACH", "BEGAN", "BEGIN", "BEING", "BELOW", "BENCH", "BERRY",
    "BIRTH", "BLACK", "BLADE", "BLAME", "BLANK", "BLAST", "BLEND", "BLESS", "BLIND", "BLOCK",
    "BLOOM", "BOARD", "BOOST", "BOOTH", "BOUND", "BRAIN", "BRAND", "BRAVE", "BREAD", "BREAK",
    "BREED", "BRICK", "BRIDE", "BRIEF", "BRING", "BROAD", "BROKE", "BROWN", "BRUSH", "BUILD",
    "BUILT", "BUNCH", "BUYER", "CABIN", "CABLE", "CANDY", "CARGO", "CARRY", "CATCH", "CAUSE",
    "CEDAR", "CHAIN", "CHAIR", "CHALK", "CHARM", "CHART", "CHASE", "CHEAP", "CHECK", "CHEEK",
    "CHESS", "CHEST", "CHIEF", "CHILD", "CHILL", "CHOIR", "CHOSE", "CIVIC", "CLAIM", "CLASS",
    "CLEAN", "CLEAR", "CLERK", "CLICK", "CLIFF", "CLIMB", "CLOCK", "CLOSE", "CLOTH", "CLOUD",
    "COACH", "COAST", "COLOR", "COMET", "COMIC", "CORAL", "COUCH", "COUNT", "COURT", "COVER",
    "CRAFT", "CRANE", "CRASH", "CREAM", "CREEK", "CREST", "CRISP", "CROWD", "CROWN", "CRUSH",
    "CURVE", "CYCLE", "DAILY", "DANCE", "DATED", "DEALT", "DEBUT", "DELAY", "DELTA", "DENSE",
    "DEPTH", "DIARY", "DINER", "DOUBT", "DOZEN", "DRAFT", "DRAMA", "DRAWN", "DREAM", "DRESS",
    "DRIFT", "DRINK", "DRIVE", "EAGER", "EARLY", "EARTH", "EIGHT", "ELITE", "EMBER", "EMPTY",
    "ENJOY", "ENTER", "ENTRY", "EQUAL", "ERROR", "EVENT", "EVERY", "EXACT", "EXIST", "EXTRA",
    "FAITH", "FALSE", "FANCY", "FAVOR", "FEAST", "FIBER", "FIELD", "FIFTH", "FIFTY", "FIGHT",
    "FINAL", "FIRST", "FIXED", "FLAME", "FLASH", "FLEET", "FLESH", "FLOAT", "FLOOD", "FLOOR",
    "FLOUR", "FLUID", "FOCUS", "FORCE", "FORGE", "FORTH", "FORTY", "FORUM", "FOUND", "FRAME",
    "FRANK", "FRESH", "FRONT", "FROST", "FRUIT", "FUNNY", "GIANT", "GIVEN", "GLASS", "GLEAM",
    "GLOBE", "GLORY", "GLOVE", "GRACE", "GRADE", "GRAIN", "GRAND", "GRANT", "GRAPE", "GRAPH",
    "GRASP", "GRASS", "GREAT", "GREEN", "GREET", "GRILL", "GROUP", "GROWN", "GUARD", "GUESS",
    "GUEST", "GUIDE", "HABIT", "HAPPY", "HARSH", "HEART", "HEAVY", "HEDGE", "HELLO", "HONEY",
    "HONOR", "HORSE", "HOTEL", "HOUSE", "HUMAN", "HUMOR", "IDEAL", "IMAGE", "INDEX", "INNER",
    "INPUT", "IRONY", "ISSUE", "JELLY", "JEWEL", "JOINT", "JOKER", "JUDGE", "JUICE", "JUMBO",
    "KNIFE", "KNOCK", "KNOWN", "LABEL", "LABOR", "LARGE", "LASER", "LATER", "LAUGH", "LAYER",
    "LEARN", "LEASE", "LEAST", "LEAVE", "LEGAL", "LEMON", "LEVEL", "LIGHT", "LIMIT", "LINEN",
    "LOCAL", "LOGIC", "LOOSE", "LOVER", "LOWER", "LUCKY", "LUNCH", "MAGIC", "MAJOR", "MAKER",
    "MAPLE", "MARCH", "MATCH", "MAYOR", "MEDIA", "MELON", "MERCY", "MERGE", "MERIT", "METAL",
    "METER", "MIGHT", "MINOR", "MINUS", "MIXED", "MODEL", "MONEY", "MONTH", "MORAL", "MOTOR",
    "MOUNT", "MOUSE", "MOUTH", "MOVIE", "MUSIC", "NAVAL", "NERVE", "NEVER", "NEWLY", "NIGHT",
    "NOBLE", "NOISE", "NORTH", "NOTED", "NOVEL", "NURSE", "OCEAN", "OFFER", "OFTEN", "OLIVE",
    "ONION", "ORBIT", "ORDER", "OTHER", "OUGHT", "OUTER", "OWNER", "PAINT", "PANEL", "PAPER",
    "PARTY", "PASTA", "PATCH", "PAUSE", "PEACE", "PEACH", "PEARL", "PEDAL", "PENNY", "PHASE",
    "PHONE", "PHOTO", "PIANO", "PIECE", "PILOT", "PINCH", "PITCH", "PIVOT", "PIZZA", "PLACE",
    "PLAIN", "PLANE", "PLANT", "PLATE", "PLAZA", "POINT", "POKER", "POLAR", "PORCH", "POUND",
    "POWER", "PRESS", "PRICE", "PRIDE", "PRIME", "PRINT", "PRIOR", "PRIZE", "PROOF", "PROUD",
    "PROVE", "PULSE", "PUNCH", "PUPIL", "QUART", "QUEEN", "QUEST", "QUICK", "QUIET", "QUILT",
    "QUITE", "QUOTA", "QUOTE", "RADAR", "RADIO", "RAISE", "RALLY", "RANCH", "RANGE", "RAPID",
    "RATIO", "REACH", "REACT", "READY", "REALM", "REBEL", "REFER", "RELAX", "REPLY", "RIDER",
    "RIDGE", "RIGHT", "RIGID", "RIVER", "ROAST", "ROBOT", "ROCKY", "ROGER", "ROMAN", "ROUGH",
    "ROUND", "ROUTE", "ROYAL", "RURAL", "SALAD", "SALSA", "SAUCE", "SCALE", "SCENE", "SCENT",
    "SCOPE", "SCORE", "SCOUT", "SCRAP", "SEVEN", "SHADE", "SHAKE", "SHALL", "SHAPE", "SHARE",
    "SHARK", "SHARP", "SHEEP", "SHEER", "SHEET", "SHELF", "SHELL", "SHIFT", "SHINE", "SHIRT",
    "SHOCK", "SHORE", "SHORT", "SHOUT", "SHOWN", "SIGHT", "SIGMA", "SILLY", "SINCE", "SIXTH",
    "SIXTY", "SIZED", "SKILL", "SLATE", "SLEEP", "SLICE", "SLIDE", "SLOPE", "SMALL", "SMART",
    "SMILE", "SMOKE", "SNACK", "SOLAR", "SOLID", "SOLVE", "SORRY", "SOUND", "SOUTH", "SPACE",
    "SPARE", "SPARK", "SPEAK", "SPEED", "SPEND", "SPICE", "SPINE", "SPLIT", "SPOKE", "SPORT",
    "SPRAY", "SQUAD", "STACK", "STAFF", "STAGE", "STAMP", "STAND", "START", "STATE", "STEAM",
    "STEEL", "STEEP", "STEER", "STICK", "STILL", "STOCK", "STONE", "STOOD", "STORE", "STORM",
    "STORY", "STOVE", "STRAP", "STRAW", "STRIP", "STUDY", "STUFF", "STYLE", "SUGAR", "SUITE",
    "SUNNY", "SUPER", "SWEET", "SWING", "TABLE", "TASTE", "TEACH", "TEETH", "TEMPO", "THANK",
    "THEME", "THERE", "THICK", "THING", "THINK", "THIRD", "THOSE", "THREE", "THREW", "THROW",
    "THUMB", "TIGER", "TIGHT", "TIMER", "TITLE", "TOAST", "TODAY", "TOPIC", "TOTAL", "TOUCH",
    "TOUGH", "TOWER", "TRACK", "TRADE", "TRAIL", "TRAIN", "TRAIT", "TREAT", "TREND", "TRIAL",
    "TRIBE", "TRICK", "TRIED", "TROOP", "TRUCK", "TRULY", "TRUMP", "TRUST", "TRUTH", "TULIP",
    "TWICE", "TWIST", "ULTRA", "UNCLE", "UNDER", "UNION", "UNITY", "UNTIL", "UPPER", "UPSET",
    "URBAN", "USAGE", "USUAL", "VALID", "VALUE", "VALVE", "VAULT", "VENUE", "VERSE", "VIDEO",
    "VIGOR", "VILLA", "VINYL", "VIRAL", "VISIT", "VITAL", "VIVID", "VOCAL", "VOICE", "VOTER",
    "WAGON", "WAIST", "WASTE", "WATCH", "WATER", "WEARY", "WEAVE", "WEDGE", "WHALE", "WHEAT",
    "WHEEL", "WHERE", "WHICH", "WHILE", "WHITE", "WHOLE", "WHOSE", "WIDEN", "WIDTH", "WOMAN",
    "WORLD", "WORRY", "WORSE", "WORST", "WORTH", "WOULD", "WOUND", "WRITE", "WRONG", "WROTE",
    "YACHT", "YEARN", "YEAST", "YIELD", "YOUNG", "YOUTH", "ZEBRA", "ZESTY",
]


def is_valid_wordle_guess(word: str) -> bool:
    clean = (word or "").strip().upper()
    if len(clean) != 5 or not clean.isascii() or not clean.isalpha():
        return False
    words_set, _ = _load_boggle_dictionary()
    return (clean in words_set) or (clean in WORDLE_ANSWERS)


def evaluate_wordle_guess(guess: str, target: str) -> List[str]:
    """Exact two-pass Wordle scoring handling duplicate letters properly."""
    g = (guess or "").strip().upper()
    t = (target or "").strip().upper()
    statuses = ["gray"] * 5
    remaining_counts: Dict[str, int] = {}

    for i in range(5):
        if g[i] == t[i]:
            statuses[i] = "green"
        else:
            remaining_counts[t[i]] = remaining_counts.get(t[i], 0) + 1

    for i in range(5):
        if statuses[i] == "green":
            continue
        ch = g[i]
        if remaining_counts.get(ch, 0) > 0:
            statuses[i] = "yellow"
            remaining_counts[ch] -= 1

    return statuses


def generate_wordle(
    daily: bool = False,
    seed: Optional[Any] = None,
    custom_word: Optional[str] = None,
) -> Dict[str, Any]:
    if custom_word:
        clean = custom_word.strip().upper()
        if not is_valid_wordle_guess(clean):
            raise ValueError("Custom Wordle word must be exactly 5 English letters.")
        return {
            "target": clean,
            "daily": False,
            "custom": True,
            "title": "Custom Partner Wordle",
        }
    rng = _make_rng(seed=seed, daily_salt="wordle" if daily else None)
    target = rng.choice(WORDLE_ANSWERS)
    title = f"Daily Wordle ({date.today().isoformat()})" if daily else "Unlimited Wordle"
    return {
        "target": target,
        "daily": bool(daily),
        "custom": False,
        "title": title,
    }


# ==============================================================================
# 4. CONNECTIONS (4x4 CATEGORY GROUPING)
# ==============================================================================

_CONNECTIONS_PACKS: List[Dict[str, Any]] = [
    {
        "title": "Sunday Morning",
        "groups": [
            {"color": "yellow", "category": "Coffeehouse Orders", "items": ["LATTE", "MOCHA", "AMERICANO", "CORTADO"]},
            {"color": "green", "category": "Breakfast Pastries", "items": ["CROISSANT", "SCONE", "DANISH", "MUFFIN"]},
            {"color": "blue", "category": "Newspaper Sections", "items": ["OPINION", "CROSSWORD", "SPORTS", "METRO"]},
            {"color": "purple", "category": "___ Toast", "items": ["FRENCH", "AVOCADO", "CINNAMON", "WEDDING"]},
        ],
    },
    {
        "title": "Movie Night",
        "groups": [
            {"color": "yellow", "category": "Movie Theater Snacks", "items": ["POPCORN", "NACHOS", "PRETZEL", "RAISINETS"]},
            {"color": "green", "category": "Film Genres", "items": ["THRILLER", "NOIR", "ROMCOM", "WESTERN"]},
            {"color": "blue", "category": "Oscar Categories", "items": ["SCORE", "COSTUME", "EDITING", "SOUND"]},
            {"color": "purple", "category": "Words Before 'Screen'", "items": ["SILVER", "GREEN", "SPLIT", "TOUCH"]},
        ],
    },
    {
        "title": "Hidden Bonds",
        "groups": [
            {"color": "yellow", "category": "Card Games", "items": ["HEARTS", "SPADES", "BRIDGE", "RUMMY"]},
            {"color": "green", "category": "Citrus Fruits", "items": ["LEMON", "LIME", "POMELO", "YUZU"]},
            {"color": "blue", "category": "NBA Teams (Singular)", "items": ["HEAT", "MAGIC", "JAZZ", "THUNDER"]},
            {"color": "purple", "category": "___ Club", "items": ["BOOK", "COMEDY", "SANDWICH", "COUNTRY"]},
        ],
    },
    {
        "title": "Coastal Drive",
        "groups": [
            {"color": "yellow", "category": "Parts of a Car", "items": ["CLUTCH", "AXLE", "FENDER", "TRUNK"]},
            {"color": "green", "category": "Shoreline Finds", "items": ["DRIFTWOOD", "SEAGLASS", "KELP", "CONCH"]},
            {"color": "blue", "category": "Things with Lanes", "items": ["HIGHWAY", "BOWLING", "SWIMMING", "SHIPPING"]},
            {"color": "purple", "category": "Cape ___", "items": ["COD", "MAY", "CANAVERAL", "FEAR"]},
        ],
    },
    {
        "title": "Kitchen Counter",
        "groups": [
            {"color": "yellow", "category": "Italian Cheeses", "items": ["BURRATA", "RICOTTA", "PECORINO", "ASIAGO"]},
            {"color": "green", "category": "Herbs", "items": ["THYME", "TARRAGON", "SAGE", "CHIVES"]},
            {"color": "blue", "category": "Baking Actions", "items": ["FOLD", "WHISK", "PROOF", "CREAM"]},
            {"color": "purple", "category": "___ Board", "items": ["CUTTING", "CHESS", "IRON", "CIRCUIT"]},
        ],
    },
    {
        "title": "On the Field",
        "groups": [
            {"color": "yellow", "category": "Baseball Pitches", "items": ["SLIDER", "CURVE", "SPLITTER", "CHANGEUP"]},
            {"color": "green", "category": "Golf Clubs", "items": ["DRIVER", "WEDGE", "PUTTER", "IRON"]},
            {"color": "blue", "category": "Things That Are Swept", "items": ["SERIES", "FLOOR", "CHIMNEY", "MINES"]},
            {"color": "purple", "category": "Grand ___", "items": ["SLAM", "CANYON", "PIANO", "CENTRAL"]},
        ],
    },
    {
        "title": "Double Meanings",
        "groups": [
            {"color": "yellow", "category": "Shade of Blue", "items": ["COBALT", "NAVY", "CERULEAN", "TEAL"]},
            {"color": "green", "category": "Footwear", "items": ["LOAFER", "MULE", "CLOG", "OXFORD"]},
            {"color": "blue", "category": "Words with Double Letters", "items": ["BOOKKEEPER", "BALLOON", "COFFEE", "TOFFEE"]},
            {"color": "purple", "category": "Things Called a 'Tank'", "items": ["AQUARIUM", "RESERVOIR", "CAMISOLE", "ARMOR"]},
        ],
    },
    {
        "title": "Travel Packing",
        "groups": [
            {"color": "yellow", "category": "Carry-On Essentials", "items": ["PASSPORT", "CHARGER", "EARBUDS", "SUNGLASSES"]},
            {"color": "green", "category": "Airport Areas", "items": ["CONCOURSE", "RUNWAY", "TARMAC", "CUSTOMS"]},
            {"color": "blue", "category": "Boardwalk Games", "items": ["SKEEBALL", "RINGTOSS", "CLAW", "DARTS"]},
            {"color": "purple", "category": "Check-___", "items": ["IN", "OUT", "LIST", "MATE"]},
        ],
    },
    {
        "title": "Night Out",
        "groups": [
            {"color": "yellow", "category": "Cocktail Garnishes", "items": ["OLIVE", "TWIST", "CHERRY", "MINT"]},
            {"color": "green", "category": "Jazz Instruments", "items": ["TRUMPET", "SAXOPHONE", "UPRIGHT", "VIBES"]},
            {"color": "blue", "category": "Broadway Musicals", "items": ["WICKED", "CHICAGO", "CABARET", "RENT"]},
            {"color": "purple", "category": "Red ___", "items": ["CARPET", "HERRING", "SOX", "VELVET"]},
        ],
    },
    {
        "title": "Sharp Minds",
        "groups": [
            {"color": "yellow", "category": "Greek Letters", "items": ["ALPHA", "DELTA", "SIGMA", "OMEGA"]},
            {"color": "green", "category": "Desk Tools", "items": ["STAPLER", "RULER", "BINDER", "HIGHLIGHTER"]},
            {"color": "blue", "category": "Classic Puzzles", "items": ["SUDOKU", "KENKEN", "NONOGRAM", "ACROSTIC"]},
            {"color": "purple", "category": "Paper ___", "items": ["CLIP", "TIGER", "TRAIL", "MOON"]},
        ],
    },
]


def generate_connections(
    pack_index: Optional[int] = None,
    daily: bool = False,
    seed: Optional[Any] = None,
) -> Dict[str, Any]:
    rng = _make_rng(seed=seed, daily_salt="connections" if daily else None)
    if pack_index is not None:
        idx = int(pack_index) % len(_CONNECTIONS_PACKS)
    else:
        idx = rng.randrange(len(_CONNECTIONS_PACKS))
    pack = _CONNECTIONS_PACKS[idx]
    groups = [
        {
            "color": g["color"],
            "category": g["category"],
            "items": [str(it).upper() for it in g["items"]],
        }
        for g in pack["groups"]
    ]
    tiles = [item for g in groups for item in g["items"]]
    rng.shuffle(tiles)
    title = f"Daily Connections — {pack['title']}" if daily else pack["title"]
    return {
        "title": title,
        "tiles": tiles,
        "groups": groups,
    }


def evaluate_connections_guess(
    selected: List[str],
    groups: List[Dict[str, Any]],
) -> Dict[str, Any]:
    picked = {str(s).strip().upper() for s in selected if str(s).strip()}
    if len(picked) != 4:
        raise ValueError("Select exactly 4 tiles to submit.")

    best_overlap = 0
    for grp in groups:
        grp_set = {str(x).upper() for x in grp["items"]}
        if picked == grp_set:
            return {"matched": True, "one_away": False, "group": grp}
        best_overlap = max(best_overlap, len(picked & grp_set))

    return {
        "matched": False,
        "one_away": best_overlap == 3,
        "group": None,
    }


# ==============================================================================
# 5. SPECTRUM (WAVELENGTH-STYLE COUCH PARTY GAME)
# ==============================================================================

_SPECTRUM_CARDS: List[Tuple[str, str]] = [
    ("Underrated", "Overrated"),
    ("Good Movie", "Bad Movie"),
    ("Terrible First Date", "Amazing First Date"),
    ("Mild", "Spicy"),
    ("Cheap", "Expensive"),
    ("Forgivable", "Unforgivable"),
    ("Useless Invention", "World-Changing Invention"),
    ("Relaxing", "Stressful"),
    ("Quiet", "Loud"),
    ("Guilty Pleasure", "Critically Acclaimed"),
    ("Morning Person", "Night Owl"),
    ("Comfort Food", "Fine Dining"),
    ("Needs Luck", "Needs Skill"),
    ("Awkward", "Smooth"),
    ("Boring Hobby", "Thrilling Hobby"),
    ("Tiny", "Massive"),
    ("Trendy Fad", "Timeless Classic"),
    ("Best Cold", "Best Piping Hot"),
    ("Villain Energy", "Hero Energy"),
    ("Easy to Learn", "Impossible to Master"),
    ("Couch Potato Activity", "Outdoorsy Adventure"),
    ("Hard to Pronounce", "Easy to Pronounce"),
    ("Overpacked Bag", "Minimalist Packing"),
    ("Good Superpower", "Curse in Disguise"),
    ("Tastes Better Homemade", "Better at a Restaurant"),
    ("Bad Excuse", "Valid Excuse"),
    ("Introvert Paradise", "Extrovert Dream"),
    ("Chaotic", "Organized"),
    ("Nostalgic", "Futuristic"),
    ("Snack", "Full Meal"),
    ("Weak Coffee", "Rocket Fuel"),
    ("Needs Salt", "Already Too Salty"),
    ("Tourist Trap", "Hidden Gem"),
    ("Sad Song", "Party Anthem"),
    ("Low Maintenance", "High Maintenance"),
    ("Smart Purchase", "Impulse Regret"),
    ("Best Solo", "Better Together"),
    ("Underrated City", "Overhyped City"),
    ("Dry Humor", "Slapstick Comedy"),
    ("Slow Burn", "Instant Action"),
    ("Flimsy", "Indestructible"),
    ("Cozy Weather", "Miserable Weather"),
    ("Unpopular Opinion", "Universal Truth"),
    ("Forgotten", "Unforgettable"),
    ("Harmless Fib", "Total Scandal"),
    ("Sweet", "Savory"),
    ("Retro", "Modern"),
    ("Safe Bet", "Wild Gamble"),
    ("Short-Lived", "Forever"),
    ("Messy Food", "Tidy Finger Food"),
]


def generate_spectrum_deck(
    count: int = 10,
    seed: Optional[Any] = None,
) -> Dict[str, Any]:
    rng = _make_rng(seed=seed)
    cards_pool = list(_SPECTRUM_CARDS)
    rng.shuffle(cards_pool)
    rounds = []
    for i in range(min(count, len(cards_pool))):
        left, right = cards_pool[i]
        target = rng.randint(8, 92)
        rounds.append(
            {
                "round_num": i + 1,
                "left": left,
                "right": right,
                "target": target,
            }
        )
    return {
        "title": "Spectrum — Couch Mind-Meld",
        "rounds": rounds,
    }


def score_spectrum(target: int, guess: int) -> Tuple[int, str]:
    diff = abs(int(target) - int(guess))
    if diff <= 4:
        return 4, "Bullseye! +4"
    if diff <= 10:
        return 3, "Great! +3"
    if diff <= 16:
        return 2, "Close! +2"
    return 0, "Missed! +0"


# ==============================================================================
# 6. TRIVIA DUEL
# ==============================================================================

_TRIVIA_BANK: List[Dict[str, Any]] = [
    # movies_tv
    {"category": "movies_tv", "question": "Which 1994 film famously ends with Andy Dufresne reuniting with Red on a beach in Zihuatanejo?", "options": ["The Shawshank Redemption", "Pulp Fiction", "Forrest Gump", "Good Will Hunting"], "correct_index": 0, "fun_fact": "It earned 7 Academy Award nominations and topped IMDb's audience ratings for years."},
    {"category": "movies_tv", "question": "What fictional paper company is the setting for the U.S. version of 'The Office'?", "options": ["Wernham Hogg", "Dunder Mifflin", "Vance Refrigeration", "Sabre Tech"], "correct_index": 1, "fun_fact": "Set in Scranton, Pennsylvania, Dunder Mifflin sold paper until acquired by Sabre in Season 6."},
    {"category": "movies_tv", "question": "In 'Spirited Away', what is the name of the faceless spirit who offers gold inside the bathhouse?", "options": ["Haku", "Kamaji", "No-Face", "Calcifer"], "correct_index": 2, "fun_fact": "Hayao Miyazaki's 2001 masterpiece won the Oscar for Best Animated Feature."},
    {"category": "movies_tv", "question": "Which director helmed both 'Parasite' and 'Memories of Murder'?", "options": ["Park Chan-wook", "Bong Joon-ho", "Lee Chang-dong", "Hirokazu Kore-eda"], "correct_index": 1, "fun_fact": "Parasite became the first non-English-language film to win Best Picture."},
    {"category": "movies_tv", "question": "What song does Marty McFly play at the Enchantment Under the Sea dance in 'Back to the Future'?", "options": ["Power of Love", "Johnny B. Goode", "Earth Angel", "Great Balls of Fire"], "correct_index": 1, "fun_fact": "Chuck Berry's cousin Marvin jokes about the 'new sound' over the phone during the solo."},
    {"category": "movies_tv", "question": "Which prestige HBO series takes place mostly inside the Waystar Royco media empire?", "options": ["Billions", "Succession", "The Bear", "Severance"], "correct_index": 1, "fun_fact": "The series swept major drama Emmys across its 4-season run."},
    {"category": "movies_tv", "question": "In 'The Princess Bride', what three-word phrase starts Inigo Montoya's famous introduction?", "options": ["Stand back now", "Hello, my name", "Prepare for battle", "Remember this face"], "correct_index": 1, "fun_fact": "Mandy Patinkin has called Inigo Montoya his favorite role ever."},
    {"category": "movies_tv", "question": "Which Pixar movie begins with an unforgettable silent-montage love story for Carl and Ellie?", "options": ["Inside Out", "Soul", "Up", "WALL-E"], "correct_index": 2, "fun_fact": "The 4-minute 'Married Life' sequence won Michael Giacchino an Oscar for Original Score."},
    {"category": "movies_tv", "question": "What is the name of the Chicago sandwich shop in Season 1 of 'The Bear'?", "options": ["The Original Beef", "Carmine's Kitchen", "Al's Italian Deli", "Evergreen Table"], "correct_index": 0, "fun_fact": "Inspired by real Chicago institution Mr. Beef in River North."},
    # food_travel
    {"category": "food_travel", "question": "Which Italian city is the birthplace of true Neapolitan pizza with San Marzano tomatoes and mozzarella di bufala?", "options": ["Rome", "Bologna", "Naples", "Palermo"], "correct_index": 2, "fun_fact": "Traditional Neapolitan pizzaiolo craft is on UNESCO's Intangible Cultural Heritage list."},
    {"category": "food_travel", "question": "What spice gives Spanish paella both its signature golden-yellow hue and floral aroma?", "options": ["Turmeric", "Saffron", "Paprika", "Cardamom"], "correct_index": 1, "fun_fact": "Each Crocus sativus flower yields only three crimson stigmas, harvested by hand."},
    {"category": "food_travel", "question": "Which U.S. city is known for serving toasted ravioli and gooey butter cake?", "options": ["Kansas City", "St. Louis", "Cincinnati", "Louisville"], "correct_index": 1, "fun_fact": "Both beloved treats trace back to mid-20th-century bakeries and restaurants on 'The Hill'."},
    {"category": "food_travel", "question": "In Japan, what do the green trains of Tokyo's Yamanote Line travel around?", "options": ["Only Haneda Airport", "A central loop around downtown Tokyo", "Mount Fuji's base", "The Sea of Japan coast"], "correct_index": 1, "fun_fact": "A full loop of all 30 stations takes roughly one hour."},
    {"category": "food_travel", "question": "Which grape variety is exclusively used in traditional French Chablis?", "options": ["Sauvignon Blanc", "Pinot Grigio", "Chardonnay", "Chenin Blanc"], "correct_index": 2, "fun_fact": "Chablis's Kimmeridgian limestone soils impart crisp mineral notes."},
    {"category": "food_travel", "question": "What Mexican dish consists of tortillas dipped in rich chili sauce, stuffed, rolled, and baked?", "options": ["Chilaquiles", "Enchiladas", "Sopes", "Tamales"], "correct_index": 1, "fun_fact": "'Enchilada' literally comes from 'enchilar' — to season or coat with chili."},
    {"category": "food_travel", "question": "Which European capital spans both sides of the Danube River, uniting historic Buda and Pest?", "options": ["Vienna", "Prague", "Budapest", "Belgrade"], "correct_index": 2, "fun_fact": "Hilly Buda, flat Pest, and Obuda officially merged into one city in 1873."},
    {"category": "food_travel", "question": "What fermented tea drink has been enjoyed in East Asia for centuries and became famous worldwide for its tangy fizz?", "options": ["Matcha", "Kombucha", "Oolong", "Rooibos"], "correct_index": 1, "fun_fact": "Brewed with a SCOBY — a symbiotic culture of bacteria and yeast."},
    {"category": "food_travel", "question": "Which U.S. national park features the iconic granite monolith El Capitan?", "options": ["Zion", "Glacier", "Yosemite", "Acadia"], "correct_index": 2, "fun_fact": "El Capitan rises roughly 3,000 feet vertically above Yosemite Valley."},
    # science_nature
    {"category": "science_nature", "question": "Which planet in our solar system has the shortest day, spinning once in under 10 hours?", "options": ["Mercury", "Mars", "Jupiter", "Neptune"], "correct_index": 2, "fun_fact": "Jupiter rotates every ~9 hours 55 minutes, bulging visibly at its equator."},
    {"category": "science_nature", "question": "How many hearts does an octopus have?", "options": ["One", "Two", "Three", "Four"], "correct_index": 2, "fun_fact": "Two branchial hearts pump blood through the gills, and one systemic heart serves the body."},
    {"category": "science_nature", "question": "What is the chemical symbol for Tungsten, derived from the mineral wolframite?", "options": ["Tu", "Tg", "W", "Tn"], "correct_index": 2, "fun_fact": "Tungsten has the highest melting point of any metallic element (3,422 °C)."},
    {"category": "science_nature", "question": "Which gas makes up roughly 78% of Earth's dry atmosphere?", "options": ["Oxygen", "Carbon Dioxide", "Argon", "Nitrogen"], "correct_index": 3, "fun_fact": "Oxygen accounts for ~21% and Argon for ~0.93%."},
    {"category": "science_nature", "question": "What part of a flowering plant develops into a seed after pollination?", "options": ["Sepal", "Ovule", "Anther", "Petal"], "correct_index": 1, "fun_fact": "Meanwhile, the surrounding ovary often ripens into the fruit."},
    {"category": "science_nature", "question": "Which bird is capable of true sustained backward flight?", "options": ["Kingfisher", "Swift", "Hummingbird", "Barn Swallow"], "correct_index": 2, "fun_fact": "Their ball-and-socket shoulder joints rotate 180 degrees to generate lift on both strokes."},
    {"category": "science_nature", "question": "Roughly how long does light from the Sun take to reach Earth?", "options": ["8 seconds", "8 minutes", "8 hours", "80 minutes"], "correct_index": 1, "fun_fact": "Specifically about 8 minutes and 20 seconds across 150 million kilometers."},
    {"category": "science_nature", "question": "Which blood type is known as the universal red-cell donor in emergencies?", "options": ["AB+", "O+", "O-", "A-"], "correct_index": 2, "fun_fact": "O-negative red blood cells lack A, B, and Rh(D) surface antigens."},
    {"category": "science_nature", "question": "What is the hardest naturally occurring mineral on the Mohs scale?", "options": ["Corundum", "Quartz", "Diamond", "Topaz"], "correct_index": 2, "fun_fact": "Diamond sits at 10, far above 9 (corundum/sapphire/ruby) in absolute indentation hardness."},
    # sports_history
    {"category": "sports_history", "question": "Which MLB stadium is nicknamed 'The Friendly Confines'?", "options": ["Fenway Park", "Wrigley Field", "Dodger Stadium", "Camden Yards"], "correct_index": 1, "fun_fact": "Ernie Banks popularized the phrase for the Cubs' ivy-walled ballpark, opened in 1914."},
    {"category": "sports_history", "question": "How many points is a bullseye worth in a standard game of darts?", "options": ["25", "40", "50", "60"], "correct_index": 2, "fun_fact": "Triple-20 actually scores 60 — 10 points higher than the inner bullseye!"},
    {"category": "sports_history", "question": "Who broke the four-minute mile barrier in Oxford on May 6, 1954?", "options": ["Roger Bannister", "Paavo Nurmi", "Jim Ryun", "Sebastian Coe"], "correct_index": 0, "fun_fact": "Bannister clocked 3:59.4 while studying to become a neurologist."},
    {"category": "sports_history", "question": "Which ancient wonder stood on the island of Pharos in Alexandria, Egypt?", "options": ["The Colossus", "The Great Lighthouse", "The Hanging Gardens", "The Temple of Artemis"], "correct_index": 1, "fun_fact": "Its mirror-reflected beacon guided Mediterranean sailors for over a millennium."},
    {"category": "sports_history", "question": "In 1903, who won the very first modern baseball World Series?", "options": ["New York Giants", "Pittsburgh Pirates", "Boston Americans", "Chicago Cubs"], "correct_index": 2, "fun_fact": "Boston (now the Red Sox) defeated Honus Wagner's Pirates 5 games to 3 in a best-of-9."},
    {"category": "sports_history", "question": "Which tennis Grand Slam is the only one still played on grass courts?", "options": ["US Open", "French Open", "Australian Open", "Wimbledon"], "correct_index": 3, "fun_fact": "Every blade at the All England Club is kept at an exact 8 millimeters."},
    {"category": "sports_history", "question": "What year did Apollo 11 land the first humans on the Moon?", "options": ["1965", "1968", "1969", "1971"], "correct_index": 2, "fun_fact": "Neil Armstrong and Buzz Aldrin touched down at Tranquility Base on July 20, 1969."},
    {"category": "sports_history", "question": "Which chess piece can only ever move to squares of a single color for the entire game?", "options": ["Rook", "Knight", "Bishop", "Queen"], "correct_index": 2, "fun_fact": "A knight alternates colors every single move, whereas a bishop never leaves its starting color."},
    {"category": "sports_history", "question": "Which NFL city's teams uniquely share black and gold uniforms across baseball, hockey, and football?", "options": ["Boston", "Pittsburgh", "Cleveland", "Seattle"], "correct_index": 1, "fun_fact": "The Pirates, Penguins, and Steelers all wear variations of the city flag's black and gold."},
    # geography
    {"category": "geography", "question": "Which country has more natural lakes than the rest of the world combined?", "options": ["Finland", "Canada", "Russia", "Norway"], "correct_index": 1, "fun_fact": "Canada holds roughly 60% of all natural lakes on Earth."},
    {"category": "geography", "question": "Which U.S. state touches only one other state?", "options": ["Florida", "Maine", "Hawaii", "Rhode Island"], "correct_index": 1, "fun_fact": "Maine borders only New Hampshire among U.S. states (alongside Quebec and New Brunswick)."},
    {"category": "geography", "question": "What is the capital city of Australia?", "options": ["Sydney", "Melbourne", "Canberra", "Brisbane"], "correct_index": 2, "fun_fact": "Canberra was chosen in 1908 as a planned compromise between rivals Sydney and Melbourne."},
    {"category": "geography", "question": "Which mountain range separates Europe from Asia across Russia?", "options": ["Carpathians", "Caucasus", "Ural Mountains", "Alps"], "correct_index": 2, "fun_fact": "Spanning 2,500 km north-to-south from the Arctic coast to Kazakhstan."},
    {"category": "geography", "question": "Which South American country speaks Portuguese as its official language?", "options": ["Argentina", "Colombia", "Brazil", "Peru"], "correct_index": 2, "fun_fact": "Over 200 million people make Brazil the largest Portuguese-speaking nation by far."},
    {"category": "geography", "question": "Through which Great Lake does water NOT flow before going over Niagara Falls?", "options": ["Lake Superior", "Lake Huron", "Lake Erie", "Lake Ontario"], "correct_index": 3, "fun_fact": "Niagara Falls sits between Lake Erie and Lake Ontario, flowing north into Ontario."},
    {"category": "geography", "question": "Which African country is completely surrounded by South Africa?", "options": ["Eswatini", "Lesotho", "Botswana", "Namibia"], "correct_index": 1, "fun_fact": "Lesotho is also the only independent state on Earth situated entirely above 1,000 meters."},
    {"category": "geography", "question": "Which Nordic island nation has zero mosquitoes?", "options": ["Norway", "Finland", "Iceland", "Denmark"], "correct_index": 2, "fun_fact": "Rapid oceanic freeze-thaw cycles prevent mosquito larvae from completing development."},
    {"category": "geography", "question": "What sea separates Italy from Croatia?", "options": ["Aegean Sea", "Tyrrhenian Sea", "Adriatic Sea", "Ionian Sea"], "correct_index": 2, "fun_fact": "Venice, Split, and Dubrovnik all sit along the Adriatic coast."},
]


def generate_trivia_pack(
    category: str = "mixed",
    count: int = 8,
    seed: Optional[Any] = None,
) -> Dict[str, Any]:
    clean_cat = (category or "mixed").strip().lower()
    rng = _make_rng(seed=seed)
    if clean_cat != "mixed":
        pool = [q for q in _TRIVIA_BANK if q["category"] == clean_cat]
        if not pool:
            pool = list(_TRIVIA_BANK)
    else:
        pool = list(_TRIVIA_BANK)
    rng.shuffle(pool)
    selected = [dict(q) for q in pool[: min(count, len(pool))]]
    label = clean_cat.replace("_", " & ").title()
    return {
        "title": f"Trivia Duel — {label}",
        "category": clean_cat,
        "questions": selected,
    }


# ==============================================================================
# 7. WORD HUNT (4x4 & 5x5 BOGGLE + DICTIONARY SOLVER)
# ==============================================================================

_BOGGLE_DICE: List[str] = [
    "AAEEGN", "ABBJOO", "ACHOPS", "AFFKPS",
    "AOOTTW", "CIMOTU", "DEILRX", "DELRVY",
    "DISTTY", "EEGHNW", "EEINSU", "EHRTVW",
    "EIOSST", "ELRTTY", "HIMNQU", "HLNNRZ",
]

_BIG_BOGGLE_DICE: List[str] = [
    "AAAFRS", "AAEEEE", "AAFIRS", "ADENNN", "AEEEEM",
    "AEEGMU", "AEGMNN", "AFIRSY", "BJKQXZ", "CCNSTW",
    "CEIILT", "CEILPT", "CEIPST", "DDLNOR", "DHHLOR",
    "DHHNOT", "DHLNOR", "EIIITT", "EMOTTT", "ENSSSU",
    "FIPRSY", "GORRVW", "HIPRRY", "NOOTUW", "OOOTTU",
]

_FALLBACK_WORDS = {
    "CAT", "CATS", "DOG", "DOGS", "DOGE", "RAT", "RATS", "PINE", "PINES",
    "STAR", "STARS", "RATE", "RATES", "TEAM", "TIME", "GAME", "GAMES",
    "COUCH", "LOVE", "WORD", "WORDS", "PLAY", "CARD", "BOOK", "READ",
    "QUIZ", "QUART", "QUARTZ", "SCIENCE", "TREE", "HOME", "NOTE", "NOTES",
}

_BOGGLE_DICT_CACHE: Optional[Tuple[set[str], Dict[str, Any]]] = None


def _load_boggle_dictionary() -> Tuple[set[str], Dict[str, Any]]:
    global _BOGGLE_DICT_CACHE
    if _BOGGLE_DICT_CACHE is not None:
        return _BOGGLE_DICT_CACHE

    dict_path = Path(__file__).resolve().parent / "data" / "enable1.txt.gz"
    words: set[str] = set()
    if dict_path.is_file():
        with gzip.open(dict_path, "rt", encoding="utf-8") as f:
            for line in f:
                w = line.strip().upper()
                if 3 <= len(w) <= 16 and w.isascii() and w.isalpha():
                    words.add(w)
    else:
        words = set(_FALLBACK_WORDS)

    trie: Dict[str, Any] = {}
    for w in words:
        node = trie
        for ch in w:
            nxt = node.get(ch)
            if nxt is None:
                nxt = {}
                node[ch] = nxt
            node = nxt
        node["$"] = True

    _BOGGLE_DICT_CACHE = (words, trie)
    return _BOGGLE_DICT_CACHE


def is_valid_boggle_word(word: str) -> bool:
    clean = "".join(ch for ch in str(word or "").upper() if "A" <= ch <= "Z")
    if len(clean) < 3:
        return False
    words, _ = _load_boggle_dictionary()
    return clean in words


def solve_boggle_board(board: List[List[str]], min_len: int = 3) -> Dict[str, List[List[int]]]:
    """Return all valid dictionary words traceable on the board along with one path each."""
    _, trie = _load_boggle_dictionary()
    rows = len(board)
    cols = len(board[0]) if rows else 0
    found: Dict[str, List[List[int]]] = {}

    def dfs(
        r: int,
        c: int,
        node: Dict[str, Any],
        cur_word: str,
        visited: set[Tuple[int, int]],
        path: List[List[int]],
    ) -> None:
        tile = str(board[r][c]).upper()
        nxt_node = node
        for ch in tile:
            nxt_node = nxt_node.get(ch)
            if nxt_node is None:
                return
        next_word = cur_word + tile
        path.append([r, c])
        if nxt_node.get("$") and len(next_word) >= min_len and next_word not in found:
            found[next_word] = [pt[:] for pt in path]

        if len(nxt_node) > (1 if "$" in nxt_node else 0):
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    if dr == 0 and dc == 0:
                        continue
                    nr, nc = r + dr, c + dc
                    if 0 <= nr < rows and 0 <= nc < cols and (nr, nc) not in visited:
                        visited.add((nr, nc))
                        dfs(nr, nc, nxt_node, next_word, visited, path)
                        visited.remove((nr, nc))
        path.pop()

    for r in range(rows):
        for c in range(cols):
            dfs(r, c, trie, "", {(r, c)}, [])
    return found


def _roll_boggle_board(size: int, rng: random.Random) -> List[List[str]]:
    dice = list(_BIG_BOGGLE_DICE if size == 5 else _BOGGLE_DICE)
    rng.shuffle(dice)
    letters = []
    for die in dice:
        ch = rng.choice(die)
        letters.append("QU" if ch == "Q" else ch)
    return [letters[r * size : (r + 1) * size] for r in range(size)]


def generate_wordhunt(
    seed: Optional[Any] = None,
    board_size: int = 4,
    duration_seconds: int = 120,
    min_word_len: Optional[int] = None,
    total_rounds: int = 1,
) -> Dict[str, Any]:
    clean_size = 5 if int(board_size or 4) == 5 else 4
    min_len = int(min_word_len) if min_word_len is not None else (4 if clean_size == 5 else 3)
    dur = int(duration_seconds or 120)
    if dur not in (60, 120, 180):
        dur = 120
    rounds = 3 if int(total_rounds or 1) == 3 else 1

    rng = _make_rng(seed=seed)
    target_min_words = 55 if clean_size == 5 else 35
    best_board = _roll_boggle_board(clean_size, rng)

    if seed is None:
        best_count = len(solve_boggle_board(best_board, min_len=min_len))
        for _ in range(11):
            if best_count >= target_min_words:
                break
            cand = _roll_boggle_board(clean_size, rng)
            cnt = len(solve_boggle_board(cand, min_len=min_len))
            if cnt > best_count:
                best_board = cand
                best_count = cnt

    return {
        "title": f"Word Hunt ({clean_size}×{clean_size} Couch Boggle)",
        "board": best_board,
        "board_size": clean_size,
        "min_word_len": min_len,
        "duration_seconds": dur,
        "total_rounds": rounds,
    }


def find_word_on_board(board: List[List[str]], word: str, min_len: int = 3) -> Optional[List[Tuple[int, int]]]:
    clean = "".join(ch for ch in str(word or "").upper() if "A" <= ch <= "Z")
    if len(clean) < min_len:
        return None

    rows = len(board)
    cols = len(board[0]) if rows else 0

    def dfs(r: int, c: int, pos: int, visited: set[Tuple[int, int]]) -> Optional[List[Tuple[int, int]]]:
        tile = str(board[r][c]).upper()
        if not clean.startswith(tile, pos):
            return None
        next_pos = pos + len(tile)
        if next_pos == len(clean):
            return [(r, c)]

        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if dr == 0 and dc == 0:
                    continue
                nr, nc = r + dr, c + dc
                if 0 <= nr < rows and 0 <= nc < cols and (nr, nc) not in visited:
                    visited.add((nr, nc))
                    tail = dfs(nr, nc, next_pos, visited)
                    if tail is not None:
                        return [(r, c)] + tail
                    visited.remove((nr, nc))
        return None

    for r in range(rows):
        for c in range(cols):
            path = dfs(r, c, 0, {(r, c)})
            if path is not None:
                return path
    return None


def score_boggle_word(word: str) -> int:
    L = len("".join(ch for ch in str(word or "").upper() if "A" <= ch <= "Z"))
    if L < 3:
        return 0
    if L <= 4:
        return 1
    if L == 5:
        return 2
    if L == 6:
        return 3
    if L == 7:
        return 5
    return 11


def reconcile_wordhunt_scores(
    words_by_player: Dict[str, List[str]],
    board: Optional[List[List[str]]] = None,
    min_len: int = 3,
) -> Dict[str, Any]:
    """Cancel duplicate words found by >1 player; score unique words per player."""
    word_counts: Dict[str, int] = {}
    cleaned_map: Dict[str, List[str]] = {}
    for pid, wlist in words_by_player.items():
        seen: set[str] = set()
        uniq_list: List[str] = []
        for raw in wlist:
            w = "".join(ch for ch in str(raw).upper() if "A" <= ch <= "Z")
            if len(w) >= min_len and w not in seen:
                seen.add(w)
                uniq_list.append(w)
                word_counts[w] = word_counts.get(w, 0) + 1
        cleaned_map[pid] = uniq_list

    per_player: Dict[str, Dict[str, Any]] = {}
    for pid, uwords in cleaned_map.items():
        scored_words: List[Dict[str, Any]] = []
        total = 0
        for w in uwords:
            shared = word_counts.get(w, 0) > 1
            pts = 0 if shared else score_boggle_word(w)
            total += pts
            entry: Dict[str, Any] = {"word": w, "points": pts, "shared": shared}
            if board is not None:
                found_path = find_word_on_board(board, w, min_len=min_len)
                entry["path"] = [[r, c] for r, c in found_path] if found_path else []
            scored_words.append(entry)
        per_player[pid] = {
            "score": total,
            "unique_count": sum(1 for item in scored_words if not item["shared"]),
            "words": scored_words,
        }
    return per_player


def compute_wordhunt_missed_summary(
    board: List[List[str]],
    words_by_player: Dict[str, List[str]],
    min_len: int = 3,
    limit: int = 20,
) -> Dict[str, Any]:
    """Compute all possible words on the board and return top missed words with paths."""
    solved = solve_boggle_board(board, min_len=min_len)
    all_found: set[str] = set()
    for wlist in words_by_player.values():
        for raw in wlist:
            w = "".join(ch for ch in str(raw).upper() if "A" <= ch <= "Z")
            if w:
                all_found.add(w)

    missed_keys = [w for w in solved.keys() if w not in all_found]
    missed_keys.sort(key=lambda w: (-len(w), -score_boggle_word(w), w))
    missed_words = [
        {"word": w, "points": score_boggle_word(w), "path": solved[w]}
        for w in missed_keys[:limit]
    ]
    return {
        "total_possible_words": len(solved),
        "total_possible_points": sum(score_boggle_word(w) for w in solved),
        "found_unique_total": len(all_found & set(solved.keys())),
        "missed_words": missed_words,
    }
