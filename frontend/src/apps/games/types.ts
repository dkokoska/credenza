export type GameType =
  | "sudoku"
  | "crossword"
  | "wordle"
  | "connections"
  | "spectrum"
  | "trivia"
  | "wordhunt";

export type GameMode = "coop" | "race" | "duel";

export interface GamePlayer {
  id: string;
  name: string;
  color: "emerald" | "violet" | "amber" | "sky" | string;
  connected?: boolean;
}

export interface CrosswordThemeOption {
  index: number;
  title: string;
  theme: string;
  word_count: number;
}

export interface PicturePackOption {
  index: number;
  title: string;
  theme: string;
  picture_query: string;
  hint: string;
}

export interface GamesStatusResponse {
  status: string;
  lan_ip: string;
  join_host_hint: string;
  gemini_configured: boolean;
  active_rooms_count: number;
  games_played: number;
  custom_puzzles_count: number;
  crossword_themes?: CrosswordThemeOption[];
  picture_packs?: PicturePackOption[];
}

export interface RoomSummary {
  room_code: string;
  game_type: GameType;
  mode: GameMode;
  title: string;
  difficulty: string;
  status: "active" | "completed" | string;
  player_count: number;
  players: GamePlayer[];
  created_at: string;
  updated_at: string;
}

export interface CustomPuzzleSummary {
  id: number;
  game_type: GameType;
  theme: string;
  title: string;
  source: string;
  created_at: string;
}

export interface GameHistoryEntry {
  id: number;
  room_code: string;
  game_type: GameType;
  mode: string;
  title: string;
  difficulty: string;
  outcome: string;
  winner_name: string;
  scores: Record<string, unknown>;
  duration_seconds: number;
  completed_at: string;
}

export interface ScoreboardSummary {
  total_games: number;
  coop_wins: number;
  ties?: number;
  wins_by_player: Record<string, number>;
  games_by_type: Record<string, number>;
}

// Per-game projected payloads

export interface SudokuCursor {
  row: number | null;
  col: number | null;
  name: string;
  color: string;
}

export interface SudokuProjected {
  puzzle: {
    difficulty: string;
    daily: boolean;
    title: string;
    clues_count: number;
    givens: number[][];
  };
  state: {
    board: number[][];
    notes: number[][][];
    mistakes: number;
    hints_used: number;
    last_hint: { row: number; col: number; value: number; reason: string } | null;
    wrong_cells: [number, number][];
    winner_name?: string;
    cursors: Record<string, SudokuCursor>;
    partner_progress?: {
      id: string;
      name: string;
      color: string;
      pct: number;
      mistakes: number;
      finished: boolean;
    }[];
  };
}

export interface CrosswordClue {
  number: number;
  direction: "across" | "down";
  row: number;
  col: number;
  length: number;
  clue: string;
  answer?: string;
}

export interface CrosswordPing {
  id: string;
  from_player_id: string;
  from_name: string;
  from_color: string;
  emoji: string;
  text: string;
  clue_number: number | null;
  direction: "across" | "down";
  row: number | null;
  col: number | null;
  created_at: string;
}

export interface CrosswordContribution {
  id: string;
  name: string;
  color: string;
  cells_filled: number;
}

export interface CrosswordProjected {
  puzzle: {
    title: string;
    theme: string;
    size: string;
    difficulty?: string;
    rows: number;
    cols: number;
    mask: string[][];
    numbers: number[][];
    clues: {
      across: CrosswordClue[];
      down: CrosswordClue[];
    };
    image_data_url?: string | null;
    image_caption?: string | null;
    image_subject?: string | null;
  };
  state: {
    round_started_at: string;
    completed_duration_seconds?: number | null;
    grid: string[][];
    starter_cells?: [number, number][];
    checked_wrong: [number, number][];
    revealed_cells: [number, number][];
    pencil_cells: [number, number][];
    last_ping: CrosswordPing | null;
    solved_clue_keys: string[];
    filled_clue_keys: string[];
    filled_count: number;
    total_play_cells: number;
    contributions: CrosswordContribution[];
    hints_used: number;
    cursors: Record<
      string,
      { row: number | null; col: number | null; dir: "across" | "down"; name: string; color: string }
    >;
    status_msg: string;
  };
}

export type WordleStatus = "green" | "yellow" | "gray";

export interface WordleGuessRow {
  word: string;
  statuses: WordleStatus[];
  by_player_id?: string;
  by_name?: string;
}

export interface WordleProjected {
  puzzle: {
    title: string;
    daily: boolean;
    target: string | null;
  };
  state: {
    guesses: WordleGuessRow[];
    won: boolean;
    lost: boolean;
    winner_name?: string;
    partner_grids?: {
      id: string;
      name: string;
      color: string;
      won: boolean;
      lost: boolean;
      color_grid: WordleStatus[][];
    }[];
  };
}

export interface ConnectionsGroup {
  color: "yellow" | "green" | "blue" | "purple" | string;
  category: string;
  items: string[];
}

export interface ConnectionsProjected {
  puzzle: {
    title: string;
    tiles: string[];
    groups: ConnectionsGroup[];
    image_data_url?: string | null;
    image_caption?: string | null;
    image_subject?: string | null;
  };
  state: {
    solved_groups: ConnectionsGroup[];
    mistakes_left: number;
    my_selection: string[];
    partner_selections: Record<string, string[]>;
    last_feedback: string;
    finished: boolean;
    winner_name?: string;
    partner_progress?: {
      id: string;
      name: string;
      color: string;
      solved_count: number;
      mistakes_left: number;
      finished: boolean;
    }[];
  };
}

export interface SpectrumProjected {
  puzzle: {
    title: string;
    total_rounds: number;
    image_data_url?: string | null;
    image_caption?: string | null;
    image_subject?: string | null;
  };
  state: {
    round_index: number;
    round_num: number;
    left: string;
    right: string;
    target: number | null;
    clue_giver_id: string;
    clue_text: string;
    dial_position: number;
    phase: "guessing" | "revealed";
    team_score: number;
    round_points: number;
    round_label: string;
    round_history: {
      round_num: number;
      left: string;
      right: string;
      clue: string;
      target: number;
      guess: number;
      points: number;
      label: string;
    }[];
  };
}

export interface TriviaProjected {
  puzzle: {
    title: string;
    category: string;
    total_questions: number;
    image_data_url?: string | null;
    image_caption?: string | null;
    image_subject?: string | null;
  };
  state: {
    q_index: number;
    phase: "answering" | "revealed";
    question: string;
    options: string[];
    correct_index: number | null;
    fun_fact: string;
    my_answer: number | null | undefined;
    locked_players: Record<string, boolean>;
    all_answers: Record<string, number>;
    scores: Record<string, number>;
    streak?: Record<string, number>;
    last_awards: Record<string, number>;
    winner_name?: string;
  };
}

export interface WordHuntWordItem {
  word: string;
  points: number;
  shared?: boolean;
  path?: [number, number][];
}

export interface WordHuntProjected {
  puzzle: {
    title: string;
    board: string[][];
    board_size: number;
    min_word_len: number;
    duration_seconds: number;
    total_rounds: number;
  };
  state: {
    phase: "playing" | "results";
    round_started_at: string;
    duration_seconds: number;
    paused?: boolean;
    remaining_seconds_paused?: number | null;
    paused_by?: string;
    winner_name?: string;
    min_word_len: number;
    round_index: number;
    total_rounds: number;
    match_scores: Record<string, number>;
    round_history: { round_num: number; scores: Record<string, number> }[];
    my_words: { word: string; points: number }[];
    player_word_counts: Record<string, number>;
    last_feedback?: { word: string; accepted: boolean; reason: string } | null;
    ready_finish: Record<string, boolean>;
    reconciled: Record<
      string,
      {
        score: number;
        unique_count: number;
        words: WordHuntWordItem[];
      }
    >;
    missed_words?: WordHuntWordItem[];
    board_stats?: {
      total_possible_words?: number;
      total_possible_points?: number;
      found_unique_total?: number;
    };
  };
}

export interface ProjectedRoom<TPuzzle = any, TState = any> {
  room_code: string;
  game_type: GameType;
  mode: GameMode;
  title: string;
  difficulty: string;
  status: "active" | "completed" | string;
  players: GamePlayer[];
  created_at: string;
  updated_at: string;
  puzzle: TPuzzle;
  state: TState;
}

export interface BotPlayResponse {
  room: ProjectedRoom;
  bot_player_id: string;
  bot_name: string;
  model_used: string;
  quip: string;
  submitted_words?: string[];
  choice_index?: number;
}

export interface AiJudgeEntry {
  player: string;
  answer: string;
}

export interface AiJudgeScoreItem {
  player: string;
  score: number;
  commentary: string;
}

export interface AiJudgeResponse {
  prompt: string;
  winner: string;
  summary: string;
  scores: AiJudgeScoreItem[];
  model_used: string;
}
