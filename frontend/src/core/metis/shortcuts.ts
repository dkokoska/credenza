export interface SlashCommandDef {
  cmd: string;
  syntax: string;
  description: string;
  example: string;
  insertPrefix: string;
}

export const SLASH_COMMANDS: SlashCommandDef[] = [
  {
    cmd: "/todo",
    syntax: "/todo <title> [!p1..3] [#app] [* Top 3] [every daily|weekdays|weekly] [@ due]",
    description: "Instant zero-LLM to-do capture with optional priority, tag, pin, recurrence, or due date.",
    example: "/todo Review NVDA multiples !p1 #alpha *",
    insertPrefix: "/todo ",
  },
  {
    cmd: "/remind",
    syntax: "/remind <title> @ <when> [!p1..3] [#app] [*]",
    description: "Set a timed reminder (fires nudge, desk chime, and Telegram push).",
    example: "/remind Call broker @ tomorrow 9am !p1",
    insertPrefix: "/remind ",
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
    cmd: "/go",
    syntax: "/go <screen>",
    description: "Jump main Credenza workspace (`portfolio`, `target lock`, `antechamber`, `briefcase`, `chef`, `chronicle`).",
    example: "/go portfolio",
    insertPrefix: "/go ",
  },
  {
    cmd: "/help",
    syntax: "/help",
    description: "Show all zero-LLM Metis slash commands.",
    example: "/help",
    insertPrefix: "/help",
  },
];

export const TASK_APP_TAGS: Array<{ id: string; label: string }> = [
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
      { label: `Stress-test ${sym}`, prompt: `Stress-test buying ${sym} against my investing rules.` },
      { label: `${sym} Bull vs Bear`, prompt: `Give me a crisp bull vs bear breakdown for ${sym}.` },
      { label: `Remind ${sym}`, prompt: `/remind Review ${sym} setup @ tomorrow 9am #alpha` },
      { label: "My Top 3", prompt: "/tasks" },
    ];
  }

  if (app === "stocks" || app === "alpha") {
    return [
      { label: "Morning Brief", prompt: "Good morning, Metis" },
      { label: "Antechamber strikes", prompt: "Which Antechamber setups are closest to strike price?" },
      { label: "Portfolio check", prompt: "Summarize my portfolio risk and biggest winners/laggards." },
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

  return [
    { label: "Morning Brief", prompt: "Good morning, Metis" },
    { label: "Day Wrap", prompt: "How was our day, Metis?" },
    { label: "Open tasks", prompt: "/tasks" },
    { label: "25m Timer", prompt: "/timer 25m Focus" },
  ];
}
