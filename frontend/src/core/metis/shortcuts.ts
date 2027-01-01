export interface SlashCommandDef {
  cmd: string;
  syntax: string;
  description: string;
  example: string;
  insertPrefix: string;
}

const IS_STANDALONE_ALPHA = import.meta.env.VITE_ALPHA_STANDALONE === "true";
const IS_STANDALONE_BRIEFCASE = import.meta.env.VITE_BRIEFCASE_STANDALONE === "true";

const ALL_SLASH_COMMANDS: SlashCommandDef[] = [
  {
    cmd: "/todo",
    syntax: "/todo <title> [!p1..3] [#app] [* Top 3] [every daily|weekdays|weekly] [@ due]",
    description: "Instant zero-LLM to-do capture with optional priority, tag, pin, recurrence, or due date.",
    example: IS_STANDALONE_BRIEFCASE
      ? "/todo Review Red Sea shipping brief !p1 #briefcase *"
      : "/todo Review NVDA multiples !p1 #alpha *",
    insertPrefix: "/todo ",
  },
  {
    cmd: "/remind",
    syntax: "/remind <title> @ <when> [!p1..3] [#app] [*]",
    description: "Set a timed reminder (fires nudge, desk chime, and Telegram push).",
    example: IS_STANDALONE_BRIEFCASE
      ? "/remind Check theater sitreps @ tomorrow 8am !p1"
      : "/remind Call broker @ tomorrow 9am !p1",
    insertPrefix: "/remind ",
  },
  {
    cmd: "/done",
    syntax: "/done <task id or title>",
    description: "Complete an open task immediately (handles recurring rollovers).",
    example: IS_STANDALONE_BRIEFCASE ? "/done review shipping brief" : "/done review NVDA",
    insertPrefix: "/done ",
  },
  {
    cmd: "/check",
    syntax: "/check <TICKER>",
    description: "Zero-LLM Target Lock PT, Playbook Max Buy, and No-Fly check.",
    example: "/check NVDA",
    insertPrefix: "/check ",
  },
  {
    cmd: "/playbook",
    syntax: "/playbook",
    description: "Instant 19-holding cap, weight limits, dust & cash buffer audit.",
    example: "/playbook",
    insertPrefix: "/playbook",
  },
  {
    cmd: "/strikes",
    syntax: "/strikes",
    description: "List Antechamber setups currently in or near Buy Zone.",
    example: "/strikes",
    insertPrefix: "/strikes",
  },
  {
    cmd: "/swap",
    syntax: "/swap <BUY> [from <SELL>] [$amount]",
    description: "Instant one-in/one-out Playbook swap simulation + modal deep-link.",
    example: "/swap COST from XOM $12000",
    insertPrefix: "/swap ",
  },
  {
    cmd: "/tasks",
    syntax: "/tasks",
    description: "Show an interactive checklist of your open & Top 3 tasks right inside chat.",
    example: "/tasks",
    insertPrefix: "/tasks",
  },
  {
    cmd: "/timer",
    syntax: "/timer <minutes>m [label] | pause | resume | reset",
    description: "Control the synchronized Desk Timer across main suite and Companion Deck.",
    example: "/timer 25m Deep Work",
    insertPrefix: "/timer 25m ",
  },
  {
    cmd: "/pad",
    syntax: "/pad <note>",
    description: "Append a quick note to the synced Desk Scratchpad (omit text to view Pad).",
    example: "/pad Check COST strike at $905",
    insertPrefix: "/pad ",
  },
  {
    cmd: "/nooner",
    syntax: "/nooner [play | refresh | telegram]",
    description: "Open or play today's Nooner broadcast, or pass 'refresh' to recreate it with fresh data.",
    example: "/nooner refresh",
    insertPrefix: "/nooner ",
  },
  {
    cmd: "/dj",
    syntax: "/dj [vibe]",
    description: "Activate Radio DJ mode & queue a matching Spotify playlist.",
    example: "/dj coding",
    insertPrefix: "/dj ",
  },
  {
    cmd: "/catchup",
    syntax: "/catchup [since ...]",
    description: "Instant zero-LLM 60-second digest across markets, YT, tasks & alerts.",
    example: "/catchup since noon",
    insertPrefix: "/catchup",
  },
  {
    cmd: "/debate",
    syntax: "/debate <topic> [as contrarian|realist|futurist]",
    description: "Launch the Two-Voice Debate Desk with your chosen foil.",
    example: "/debate NVDA as realist",
    insertPrefix: "/debate ",
  },
  {
    cmd: "/mood",
    syntax: "/mood <calm|lively|war_room|socratic|radio_dj|silent> [rain|hearth|hum|off]",
    description: "Switch Metis's ambient mood (and optional Calm soundscape).",
    example: "/mood calm rain",
    insertPrefix: "/mood ",
  },
  {
    cmd: "/handoff",
    syntax: "/handoff <brief> [--gemini]",
    description: "Queue an async Desk Memo on Local 4090 (or pass --gemini for Cloud).",
    example: "/handoff Compare NVDA vs AVGO catalysts and check my rules",
    insertPrefix: "/handoff ",
  },
  {
    cmd: "/dream",
    syntax: "/dream",
    description: "Run a high-temp grounded lateral synthesis across feeds, memories & Alpha.",
    example: "/dream",
    insertPrefix: "/dream",
  },
  {
    cmd: "/closeout",
    syntax: "/closeout",
    description: "Generate today's Episodic 6 PM Closeout card combining chats, debates, todos & pick.",
    example: "/closeout",
    insertPrefix: "/closeout",
  },
  {
    cmd: "/decide",
    syntax: "/decide <call> [in 14d]",
    description: "Log a Decision Card with live ticker price snapshot and a follow-up check-in date.",
    example: "/decide Wait for NVDA under $135 before adding in 14d",
    insertPrefix: "/decide ",
  },
  {
    cmd: "/resume",
    syntax: "/resume",
    description: "Pick up where you left off across the last 48h trail, due decisions & live suite pulse.",
    example: "/resume",
    insertPrefix: "/resume",
  },
  {
    cmd: "/challenge",
    syntax: "/challenge <proposal or TICKER>",
    description: "Run an instant Playbook & saved-rules friction check against your proposal.",
    example: "/challenge Should I sell GOOG right now?",
    insertPrefix: "/challenge ",
  },
  {
    cmd: "/huddle",
    syntax: "/huddle",
    description: "Crisp 60-second Morning Huddle: movers, due decisions, overdue todos, Dream & suite pulse.",
    example: "/huddle",
    insertPrefix: "/huddle",
  },
  {
    cmd: "/run",
    syntax: "/run <playbook-slug> [target]",
    description: "Dispatch a saved procedural Metis Playbook as an async Desk Memo.",
    example: "/run earnings-prep NVDA",
    insertPrefix: "/run ",
  },
  {
    cmd: "/nightmare",
    syntax: "/nightmare",
    description: "Run an adversarial stress-test against live holdings and saved investing rules.",
    example: "/nightmare",
    insertPrefix: "/nightmare",
  },
  {
    cmd: "/briefs",
    syntax: "/briefs",
    description: "Show Sleep-Time pre-computed Pocket Briefs for earnings, buy-zone & due decisions.",
    example: "/briefs",
    insertPrefix: "/briefs",
  },
  {
    cmd: "/seed",
    syntax: "/seed [topic]",
    description: "Open the full-screen Zettel Interview Stage to turn 3 quick answers into linked atomic slips.",
    example: "/seed NVDA",
    insertPrefix: "/seed ",
  },
  {
    cmd: "/show",
    syntax: "/show <nooner|nightcap|roundtable|collector>",
    description: "Open a broadcast show directly in Metis Studio.",
    example: "/show nightcap",
    insertPrefix: "/show ",
  },
  {
    cmd: "/sleep",
    syntax: "/sleep",
    description: "Mute Metis into Silent sleep mode until 7 AM ET.",
    example: "/sleep",
    insertPrefix: "/sleep",
  },
  {
    cmd: "/wake",
    syntax: "/wake",
    description: "Cancel manual sleep and restore Metis's previous mood.",
    example: "/wake",
    insertPrefix: "/wake",
  },
  {
    cmd: "/go",
    syntax: "/go <screen>",
    description: IS_STANDALONE_ALPHA
      ? "Jump Alpha workspace (`home`, `portfolio`, `screening`, `target lock`, `antechamber`, `endgame`, `markets`, `macro`, `news`)."
      : IS_STANDALONE_BRIEFCASE
      ? "Jump Briefcase workspace (`map`, `desk`, `theaters`, `homeland`, `osint`, `whisper`)."
      : "Jump main Credenza workspace (`portfolio`, `target lock`, `antechamber`, `briefcase`, `chef`, `chronicle`).",
    example: IS_STANDALONE_BRIEFCASE ? "/go theaters" : "/go portfolio",
    insertPrefix: "/go ",
  },
  {
    cmd: "/stop",
    syntax: "/stop",
    description: "Immediately stop Metis speaking, cancel streaming, or end a live call.",
    example: "/stop",
    insertPrefix: "/stop",
  },
  {
    cmd: "/help",
    syntax: "/help",
    description: "Show all zero-LLM Metis slash commands.",
    example: "/help",
    insertPrefix: "/help",
  },
];

const BRIEFCASE_HIDDEN_SLASH_COMMANDS = new Set([
  "/check",
  "/playbook",
  "/strikes",
  "/swap",
  "/timer",
  "/pad",
  "/dj",
  "/show",
]);

const ALPHA_HIDDEN_SLASH_COMMANDS = new Set(["/timer", "/pad", "/dj", "/show"]);

export const SLASH_COMMANDS: SlashCommandDef[] = IS_STANDALONE_BRIEFCASE
  ? ALL_SLASH_COMMANDS.filter((c) => !BRIEFCASE_HIDDEN_SLASH_COMMANDS.has(c.cmd))
  : IS_STANDALONE_ALPHA
  ? ALL_SLASH_COMMANDS.filter((c) => !ALPHA_HIDDEN_SLASH_COMMANDS.has(c.cmd))
  : ALL_SLASH_COMMANDS;

const ALL_TASK_APP_TAGS: Array<{ id: string; label: string }> = [
  { id: "", label: "General" },
  { id: "alpha", label: "Alpha" },
  { id: "briefcase", label: "Briefcase" },
  { id: "chef", label: "Chef" },
  { id: "sidequest", label: "Sidequest" },
  { id: "bullpen", label: "Bullpen" },
  { id: "darkroom", label: "Darkroom" },
  { id: "tube", label: "Tube" },
  { id: "wayfinder", label: "Wayfinder" },
  { id: "parlor", label: "Parlor" },
  { id: "home", label: "Home" },
];

export const TASK_APP_TAGS: Array<{ id: string; label: string }> = IS_STANDALONE_ALPHA
  ? ALL_TASK_APP_TAGS.filter((t) => t.id === "" || t.id === "alpha" || t.id === "home")
  : IS_STANDALONE_BRIEFCASE
  ? ALL_TASK_APP_TAGS.filter((t) => t.id === "" || t.id === "briefcase")
  : ALL_TASK_APP_TAGS;

export const DUE_PRESET_CHIPS: Array<{ label: string; value: string }> = [
  { label: "Today 5pm", value: "today 5pm" },
  { label: "Tomorrow 9am", value: "tomorrow 9am" },
  { label: "Weekend", value: "weekend" },
  { label: "No date", value: "" },
];

export interface ContextChip {
  label: string;
  prompt: string;
}

export function extractSymbolFromContext(activeContext?: Record<string, unknown>): string | null {
  if (!activeContext) return null;
  const direct = String(activeContext.symbol || activeContext.ticker || "").trim().toUpperCase();
  if (/^[A-Z]{1,6}$/.test(direct)) return direct;
  const hash = String(activeContext.hash || "");
  const m = hash.match(/#\/(?:stock|pt-builder|research)\/([A-Za-z]{1,6})/);
  if (m) return m[1].toUpperCase();
  return null;
}

export function getContextChips(activeContext?: Record<string, unknown>): ContextChip[] {
  const app = String(activeContext?.active_app || "").trim().toLowerCase();
  const sym = extractSymbolFromContext(activeContext);

  if (sym) {
    return [
      { label: `Check ${sym}`, prompt: `/check ${sym}` },
      { label: `Swap -> ${sym}`, prompt: `/swap ${sym}` },
      { label: `Stress-test ${sym}`, prompt: `Stress-test buying ${sym} against my investing rules.` },
      { label: `Remind ${sym}`, prompt: `/remind Review ${sym} setup @ tomorrow 9am #alpha` },
    ];
  }

  if (app === "stocks" || app === "alpha") {
    return [
      { label: "Playbook Audit", prompt: "/playbook" },
      { label: "Strike Watch", prompt: "/strikes" },
      { label: "Morning Brief", prompt: "Good morning, Metis" },
      { label: "Open tasks", prompt: "/tasks" },
    ];
  }

  if (app === "sitroom" || app === "briefcase") {
    return [
      { label: "Briefcase Pulse", prompt: "Give me a crisp Briefcase theater and homeland pulse." },
      { label: "Market overlap", prompt: "Which active Briefcase hotspots carry market or commodity risk?" },
      { label: "Quick /todo", prompt: "/todo " },
      { label: "Open tasks", prompt: "/tasks" },
    ];
  }

  if (app === "chef") {
    return [
      { label: "Tonight's Dinner", prompt: "What's on tonight's dinner plan and prep checklist?" },
      { label: "Grocery gaps", prompt: "Check missing groceries I still need to grab." },
      { label: "25m Timer", prompt: "/timer 25m Kitchen Prep" },
      { label: "Open tasks", prompt: "/tasks" },
    ];
  }

  if (app === "sidequest") {
    return [
      { label: "Spoiler-light hint", prompt: "Give me a spoiler-light hint for my active Sidequest objective." },
      { label: "Pin Desk Note", prompt: "/pad " },
      { label: "Open tasks", prompt: "/tasks" },
      { label: "Trivia Duel", prompt: "Start a Trivia Duel in Gaming arcade!" },
    ];
  }

  if (app === "baseball" || app === "bullpen") {
    return [
      { label: "Breakout Radar", prompt: "Highlight top Bullpen breakout radar risers right now." },
      { label: "Quick /todo", prompt: "/todo " },
      { label: "Open tasks", prompt: "/tasks" },
      { label: "Morning Brief", prompt: "Good morning, Metis" },
    ];
  }

  if (app === "metis") {
    const isBriefcaseStandalone = import.meta.env.VITE_BRIEFCASE_STANDALONE === "true";
    return [
      { label: "Day Wrap", prompt: "How was our day, Metis?" },
      {
        label: "Spark Me",
        prompt: "Give me a quick Spark — a sharp debate curveball, hidden portfolio angle, or wildcard insight.",
      },
      { label: "25m Timer", prompt: "/timer 25m Focus" },
      isBriefcaseStandalone
        ? { label: "Watch Hits", prompt: "Check all active Briefcase watch rule matches." }
        : { label: "Check Stops", prompt: "/strikes" },
    ];
  }

  return [
    { label: "Morning Brief", prompt: "Good morning, Metis" },
    { label: "Day Wrap", prompt: "How was our day, Metis?" },
    { label: "Open tasks", prompt: "/tasks" },
    { label: "25m Timer", prompt: "/timer 25m Focus" },
  ];
}
