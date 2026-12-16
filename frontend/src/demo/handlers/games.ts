import type {
  ConnectionsProjected,
  CrosswordProjected,
  GamesStatusResponse,
  GameType,
  ProjectedRoom,
  RoomSummary,
  SpectrumProjected,
  SudokuProjected,
  TriviaProjected,
  WordHuntProjected,
  WordleProjected,
  WordleStatus,
} from "../../apps/games/types";
import {
  type DemoParsedRequest,
  loadSlice,
  nextNumericId,
  nowIso,
  saveSlice,
} from "../demoStore";

interface ParlorDemoState {
  rooms: Record<string, ProjectedRoom>;
  history: Array<{ id: number; room_code: string; game_type: GameType; mode: string; title: string; difficulty: string; outcome: string; winner_name: string; scores: Record<string, unknown>; duration_seconds: number; completed_at: string }>;
}

const SUDOKU_GIVENS = [
  [5, 3, 0, 0, 7, 0, 0, 0, 0],
  [6, 0, 0, 1, 9, 5, 0, 0, 0],
  [0, 9, 8, 0, 0, 0, 0, 6, 0],
  [8, 0, 0, 0, 6, 0, 0, 0, 3],
  [4, 0, 0, 8, 0, 3, 0, 0, 1],
  [7, 0, 0, 0, 2, 0, 0, 0, 6],
  [0, 6, 0, 0, 0, 0, 2, 8, 0],
  [0, 0, 0, 4, 1, 9, 0, 0, 5],
  [0, 0, 0, 0, 8, 0, 0, 7, 9],
];

const SUDOKU_SOLVED = [
  [5, 3, 4, 6, 7, 8, 9, 1, 2],
  [6, 7, 2, 1, 9, 5, 3, 4, 8],
  [1, 9, 8, 3, 4, 2, 5, 6, 7],
  [8, 5, 9, 7, 6, 1, 4, 2, 3],
  [4, 2, 6, 8, 5, 3, 7, 9, 1],
  [7, 1, 3, 9, 2, 4, 8, 5, 6],
  [9, 6, 1, 5, 3, 7, 2, 8, 4],
  [2, 8, 7, 4, 1, 9, 6, 3, 5],
  [3, 4, 5, 2, 8, 6, 1, 7, 9],
];

const MINI_CROSSWORD_ANSWERS = [
  ["S", "T", "A", "R", "S"],
  ["C", "R", "E", "D", "O"],
  ["A", "L", "P", "H", "A"],
  ["L", "E", "A", "F", "#"],
  ["E", "D", "G", "E", "#"],
];

const TRIVIA_BANK = [
  { question: "Which planet in our solar system has the highest surface gravity?", options: ["Earth", "Saturn", "Jupiter", "Neptune"], correct: 2, fact: "Jupiter's cloud-top gravity is roughly 2.5x Earth's." },
  { question: "Which financial metric divides Forward P/E by expected annual EPS growth?", options: ["Price/Book", "PEG Ratio", "EV/Sales", "Quick Ratio"], correct: 1, fact: "GARP investors use PEG ~1.0–1.5x to balance growth and valuation." },
  { question: "Who composed the 'Goldberg Variations'?", options: ["Wolfgang Mozart", "Johann Sebastian Bach", "Ludwig van Beethoven", "Claude Debussy"], correct: 1, fact: "Published by Bach in 1741." },
];

const CONNECTIONS_GROUPS = [
  { color: "yellow", category: "EQUITY VALUATION RATIOS", items: ["PEG", "P/E", "EV/EBITDA", "FCF YIELD"] },
  { color: "green", category: "CHESS PIECES", items: ["ROOK", "BISHOP", "KNIGHT", "PAWN"] },
  { color: "blue", category: "CULINARY HERBS", items: ["THYME", "BASIL", "SAGE", "DILL"] },
  { color: "purple", category: "STAR___ WORDS", items: ["BUCKS", "FALL", "GAZE", "LIGHT"] },
];

function createFreshRoom(gameType: GameType, playerId: string, playerName: string, mode = "coop", difficulty = "medium"): ProjectedRoom {
  const code = `${gameType.slice(0, 2).toUpperCase()}${Math.floor(100 + Math.random() * 899)}`;
  const players = [{ id: playerId, name: playerName, color: "emerald", connected: true }];
  const now = nowIso();

  if (gameType === "wordle") {
    const data: WordleProjected = {
      puzzle: { title: "Demo Daily Wordle", daily: true, target: null },
      state: { guesses: [], won: false, lost: false, partner_grids: [] },
    };
    return { room_code: code, game_type: "wordle", mode: mode as any, title: "Demo Daily Wordle", difficulty, status: "active", players, created_at: now, updated_at: now, ...data };
  }

  if (gameType === "connections") {
    const tiles = CONNECTIONS_GROUPS.flatMap((g) => g.items).sort(() => Math.random() - 0.5);
    const data: ConnectionsProjected = {
      puzzle: { title: "Credenza Quartet", tiles, groups: CONNECTIONS_GROUPS },
      state: { solved_groups: [], mistakes_left: 4, my_selection: [], partner_selections: {}, last_feedback: "Pick 4 related words.", finished: false },
    };
    return { room_code: code, game_type: "connections", mode: mode as any, title: "Credenza Quartet", difficulty, status: "active", players, created_at: now, updated_at: now, ...data };
  }

  if (gameType === "sudoku") {
    const board = SUDOKU_GIVENS.map((r) => [...r]);
    const notes = SUDOKU_GIVENS.map((r) => r.map(() => []));
    const data: SudokuProjected = {
      puzzle: { difficulty, daily: true, title: "Morning Sudoku", clues_count: 30, givens: SUDOKU_GIVENS },
      state: { board, notes, mistakes: 0, hints_used: 0, last_hint: null, wrong_cells: [], cursors: {} },
    };
    return { room_code: code, game_type: "sudoku", mode: mode as any, title: "Morning Sudoku", difficulty, status: "active", players, created_at: now, updated_at: now, ...data };
  }

  if (gameType === "crossword") {
    const mask = MINI_CROSSWORD_ANSWERS.map((r) => r.map((c) => (c === "#" ? "#" : ".")));
    const grid = MINI_CROSSWORD_ANSWERS.map((r) => r.map((c) => (c === "#" ? "#" : "")));
    const numbers = [
      [1, 2, 3, 4, 5],
      [6, 0, 0, 0, 0],
      [7, 0, 0, 0, 0],
      [8, 0, 0, 0, 0],
      [9, 0, 0, 0, 0],
    ];
    const data: CrosswordProjected = {
      puzzle: {
        title: "Credenza 5×5 Mini",
        theme: "Markets & Night Sky",
        size: "mini",
        rows: 5,
        cols: 5,
        mask,
        numbers,
        clues: {
          across: [
            { number: 1, direction: "across", row: 0, col: 0, length: 5, clue: "Celestial points on a clear night" },
            { number: 6, direction: "across", row: 1, col: 0, length: 5, clue: "Guiding belief or motto" },
            { number: 7, direction: "across", row: 2, col: 0, length: 5, clue: "Credenza's equity analysis app" },
            { number: 8, direction: "across", row: 3, col: 0, length: 4, clue: "Autumn foliage piece" },
            { number: 9, direction: "across", row: 4, col: 0, length: 4, clue: "Sharp boundary or advantage" },
          ],
          down: [
            { number: 1, direction: "down", row: 0, col: 0, length: 5, clue: "Weighing instrument" },
            { number: 2, direction: "down", row: 0, col: 1, length: 5, clue: "Follow closely (2 words: ___ on)" },
            { number: 3, direction: "down", row: 0, col: 2, length: 5, clue: "Not old at all, in a way (anagram: age/pa)" },
            { number: 4, direction: "down", row: 0, col: 3, length: 5, clue: "___-free or sharp border" },
            { number: 5, direction: "down", row: 0, col: 4, length: 3, clue: "Expression of wonder" },
          ],
        },
      },
      state: {
        round_started_at: now,
        grid,
        checked_wrong: [],
        revealed_cells: [],
        pencil_cells: [],
        last_ping: null,
        solved_clue_keys: [],
        filled_clue_keys: [],
        filled_count: 0,
        total_play_cells: 23,
        contributions: [],
        hints_used: 0,
        cursors: {},
        status_msg: "Interactive 5×5 Demo Mini ready!",
      },
    };
    return { room_code: code, game_type: "crossword", mode: mode as any, title: "Credenza 5×5 Mini", difficulty, status: "active", players, created_at: now, updated_at: now, ...data };
  }

  if (gameType === "trivia") {
    const q = TRIVIA_BANK[0];
    const data: TriviaProjected = {
      puzzle: { title: "Credenza Trivia Duel", category: "General & Markets", total_questions: TRIVIA_BANK.length },
      state: { q_index: 0, phase: "answering", question: q.question, options: q.options, correct_index: null, fun_fact: q.fact, my_answer: null, locked_players: {}, all_answers: {}, scores: { [playerId]: 0 }, last_awards: {} },
    };
    return { room_code: code, game_type: "trivia", mode: mode as any, title: "Credenza Trivia Duel", difficulty, status: "active", players, created_at: now, updated_at: now, ...data };
  }

  if (gameType === "spectrum") {
    const data: SpectrumProjected = {
      puzzle: { title: "Spectrum Co-Op", total_rounds: 3 },
      state: { round_index: 0, round_num: 1, left: "Cold", right: "Hot", target: 74, clue_giver_id: playerId, clue_text: "Freshly pulled espresso", dial_position: 50, phase: "guessing", team_score: 0, round_points: 0, round_label: "Dial it in!", round_history: [] },
    };
    return { room_code: code, game_type: "spectrum", mode: mode as any, title: "Spectrum Co-Op", difficulty, status: "active", players, created_at: now, updated_at: now, ...data };
  }

  const wh: WordHuntProjected = {
    puzzle: {
      title: "4×4 Word Hunt",
      board: [["S", "T", "A", "R"], ["C", "R", "E", "D"], ["A", "L", "P", "S"], ["T", "I", "M", "E"]],
      board_size: 4,
      min_word_len: 3,
      duration_seconds: 90,
      total_rounds: 1,
    },
    state: { phase: "playing", round_started_at: now, duration_seconds: 90, min_word_len: 3, round_index: 0, total_rounds: 1, match_scores: { [playerId]: 0 }, round_history: [], my_words: [], player_word_counts: { [playerId]: 0 }, ready_finish: {}, reconciled: {} },
  };
  return { room_code: code, game_type: "wordhunt", mode: mode as any, title: "4×4 Word Hunt", difficulty, status: "active", players, created_at: now, updated_at: now, ...wh };
}

function getGamesState(): ParlorDemoState {
  return loadSlice("parlor", () => ({
    rooms: {},
    history: [
      { id: 1, room_code: "DEMO1", game_type: "wordle", mode: "coop", title: "Daily Wordle", difficulty: "medium", outcome: "Solved in 4/6", winner_name: "Demo Player", scores: {}, duration_seconds: 88, completed_at: nowIso() },
    ],
  }));
}

function saveGamesState(st: ParlorDemoState): void {
  saveSlice("parlor", st);
}

export function handleGamesDemoRequest(req: DemoParsedRequest): unknown | undefined {
  const { path, method, query, body } = req;
  if (!path.startsWith("/api/games/")) return undefined;

  const st = getGamesState();

  if (path === "/api/games/status") {
    const res: GamesStatusResponse = {
      status: "ok",
      lan_ip: "demo.github.io",
      join_host_hint: "Browser Demo Mode (single-device local play)",
      gemini_configured: true,
      active_rooms_count: Object.keys(st.rooms).length,
      games_played: st.history.length,
      custom_puzzles_count: 0,
      crossword_themes: [{ index: 0, title: "Credenza 5×5 Mini", theme: "Markets & Night Sky", word_count: 10 }],
      picture_packs: [],
    };
    return res;
  }

  if (path === "/api/games/rooms" && method === "GET") {
    const list: RoomSummary[] = Object.values(st.rooms).map((r) => ({
      room_code: r.room_code,
      game_type: r.game_type,
      mode: r.mode,
      title: r.title,
      difficulty: r.difficulty,
      status: r.status,
      player_count: r.players.length,
      players: r.players,
      created_at: r.created_at,
      updated_at: r.updated_at,
    }));
    return { rooms: list };
  }

  if (path === "/api/games/rooms" && method === "POST") {
    const p = body as { game_type: GameType; mode?: string; difficulty?: string; player_id: string; player_name: string };
    const room = createFreshRoom(p.game_type, p.player_id || "p1", p.player_name || "Player", p.mode || "coop", p.difficulty || "medium");
    st.rooms[room.room_code] = room;
    saveGamesState(st);
    return { room };
  }

  const actionMatch = path.match(/^\/api\/games\/rooms\/([^/]+)\/action$/);
  if (actionMatch && method === "POST") {
    const code = decodeURIComponent(actionMatch[1]);
    const room = st.rooms[code];
    if (!room) throw new Error(`Room ${code} not found`);
    const p = body as { player_id: string; action: string; payload?: Record<string, unknown> };
    const act = p.action;
    const pl = p.payload || {};

    if (room.game_type === "wordle" && act === "guess") {
      const target = "CRISP";
      const word = String(pl.word || "").toUpperCase().slice(0, 5);
      if (word.length === 5) {
        const statuses: WordleStatus[] = word.split("").map((ch, idx) => (ch === target[idx] ? "green" : target.includes(ch) ? "yellow" : "gray"));
        room.state.guesses.push({ word, statuses, by_player_id: p.player_id });
        if (word === target) {
          room.state.won = true;
          room.puzzle.target = target;
          room.status = "completed";
        } else if (room.state.guesses.length >= 6) {
          room.state.lost = true;
          room.puzzle.target = target;
          room.status = "completed";
        }
      }
    } else if (room.game_type === "connections") {
      if (act === "toggle") {
        const tile = String(pl.tile || "");
        const sel: string[] = room.state.my_selection || [];
        room.state.my_selection = sel.includes(tile) ? sel.filter((t) => t !== tile) : sel.length < 4 ? [...sel, tile] : sel;
      } else if (act === "submit") {
        const sel: string[] = room.state.my_selection || [];
        const matched = (room.puzzle.groups as typeof CONNECTIONS_GROUPS).find((g) => sel.length === 4 && g.items.every((i) => sel.includes(i)));
        if (matched) {
          room.state.solved_groups.push(matched);
          room.puzzle.tiles = room.puzzle.tiles.filter((t: string) => !matched.items.includes(t));
          room.state.my_selection = [];
          room.state.last_feedback = `Solved: ${matched.category}!`;
          if (room.state.solved_groups.length === 4) {
            room.state.finished = true;
            room.status = "completed";
          }
        } else {
          room.state.mistakes_left = Math.max(0, room.state.mistakes_left - 1);
          room.state.last_feedback = room.state.mistakes_left === 0 ? "Out of mistakes!" : "Not quite — try again.";
          if (room.state.mistakes_left === 0) room.state.finished = true;
        }
      } else if (act === "shuffle") {
        room.puzzle.tiles = [...room.puzzle.tiles].sort(() => Math.random() - 0.5);
      }
    } else if (room.game_type === "sudoku") {
      if (act === "set_cell") {
        const r = Number(pl.row);
        const c = Number(pl.col);
        const v = Number(pl.value || 0);
        if (SUDOKU_GIVENS[r]?.[c] === 0) {
          room.state.board[r][c] = v;
          if (v > 0 && v !== SUDOKU_SOLVED[r][c]) room.state.mistakes += 1;
        }
      } else if (act === "hint") {
        for (let r = 0; r < 9; r += 1) {
          let done = false;
          for (let c = 0; c < 9; c += 1) {
            if (room.state.board[r][c] === 0) {
              room.state.board[r][c] = SUDOKU_SOLVED[r][c];
              room.state.hints_used += 1;
              done = true;
              break;
            }
          }
          if (done) break;
        }
      }
    } else if (room.game_type === "crossword") {
      if (act === "set_cell") {
        const r = Number(pl.row);
        const c = Number(pl.col);
        const ch = String(pl.letter || "").toUpperCase().slice(0, 1);
        if (room.state.grid[r]?.[c] !== "#") {
          room.state.grid[r][c] = ch;
        }
      } else if (act === "reveal_cell") {
        const r = Number(pl.row);
        const c = Number(pl.col);
        if (MINI_CROSSWORD_ANSWERS[r]?.[c] && MINI_CROSSWORD_ANSWERS[r][c] !== "#") {
          room.state.grid[r][c] = MINI_CROSSWORD_ANSWERS[r][c];
          room.state.hints_used += 1;
        }
      }
    } else if (room.game_type === "trivia") {
      const qi = room.state.q_index;
      const q = TRIVIA_BANK[qi] ?? TRIVIA_BANK[0];
      if (act === "answer") {
        const idx = Number(pl.choice_index);
        room.state.my_answer = idx;
        room.state.phase = "revealed";
        room.state.correct_index = q.correct;
        if (idx === q.correct) room.state.scores[p.player_id] = (room.state.scores[p.player_id] || 0) + 100;
      } else if (act === "next") {
        const nextIdx = (qi + 1) % TRIVIA_BANK.length;
        const nq = TRIVIA_BANK[nextIdx];
        room.state.q_index = nextIdx;
        room.state.phase = "answering";
        room.state.question = nq.question;
        room.state.options = nq.options;
        room.state.correct_index = null;
        room.state.fun_fact = nq.fact;
        room.state.my_answer = null;
      }
    } else if (room.game_type === "spectrum") {
      if (act === "move_dial") {
        room.state.dial_position = Number(pl.position ?? 50);
      } else if (act === "reveal") {
        const diff = Math.abs(room.state.dial_position - (room.state.target || 50));
        const pts = diff <= 6 ? 4 : diff <= 14 ? 3 : diff <= 24 ? 2 : 0;
        room.state.phase = "revealed";
        room.state.round_points = pts;
        room.state.team_score += pts;
        room.state.round_label = pts >= 3 ? "Bullseye!" : pts > 0 ? "Close!" : "Missed";
      } else if (act === "next_round") {
        room.state.round_index += 1;
        room.state.round_num += 1;
        room.state.phase = "guessing";
        room.state.target = 35;
        room.state.left = "Whisper";
        room.state.right = "Roar";
        room.state.clue_text = "Stadium walk-off homer";
      }
    } else if (room.game_type === "wordhunt") {
      if (act === "submit_word") {
        const w = String(pl.word || "").toUpperCase();
        if (w.length >= 3 && !room.state.my_words.some((x: { word: string }) => x.word === w)) {
          const pts = w.length * 100;
          room.state.my_words.push({ word: w, points: pts });
          room.state.match_scores[p.player_id] = (room.state.match_scores[p.player_id] || 0) + pts;
          room.state.last_feedback = { word: w, accepted: true, reason: `+${pts}` };
        }
      } else if (act === "finish") {
        room.state.phase = "results";
      }
    }

    room.updated_at = nowIso();
    saveGamesState(st);
    return { room };
  }

  const roomMatch = path.match(/^\/api\/games\/rooms\/([^/]+)(?:\/(join|leave|hint|judge|bot-play|restart))?$/);
  if (roomMatch) {
    const code = decodeURIComponent(roomMatch[1]);
    const sub = roomMatch[2];
    const room = st.rooms[code];
    if (!room) throw new Error(`Room ${code} no longer exists.`);
    if (method === "DELETE") {
      delete st.rooms[code];
      saveGamesState(st);
      return { deleted: true, room_code: code };
    }
    if (sub === "restart") {
      const next = createFreshRoom(room.game_type, room.players[0]?.id || "p1", room.players[0]?.name || "Player", room.mode, room.difficulty);
      next.room_code = code;
      st.rooms[code] = next;
      saveGamesState(st);
      return { room: next };
    }
    if (sub === "hint") {
      return { hint: "Look closely at vowel placements or shared categories!", cost: 0 };
    }
    if (sub === "leave") {
      return { left: true };
    }
    return { room };
  }

  if (path === "/api/games/history") return { history: st.history };
  if (path === "/api/games/scoreboard") {
    return { total_games: st.history.length, coop_wins: st.history.length, wins_by_player: { "Demo Player": st.history.length }, games_by_type: { wordle: 1 } };
  }
  if (path === "/api/games/custom") return { puzzles: [] };
  if (path === "/api/games/ai/theme" && method === "POST") {
    return { custom_puzzle: { id: nextNumericId(st.history, 10), game_type: "connections", theme: "Custom", title: "Demo Custom Theme", source: "demo", created_at: nowIso(), puzzle: {} } };
  }

  return { ok: true };
}
