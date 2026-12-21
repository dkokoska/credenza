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
    cmd: "/done",
    syntax: "/done <task id or title>",
    description: "Complete an open task immediately (handles recurring rollovers).",
    example: "/done review NVDA",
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
    description:
      import.meta.env.VITE_ALPHA_STANDALONE === "true"
        ? "Control the built-in Focus Timer right from Alpha."
        : "Control the synchronized Desk Timer across main suite and Companion Deck.",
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
    description:
      import.meta.env.VITE_ALPHA_STANDALONE === "true"
        ? "Jump Alpha workspace (`home`, `portfolio`, `screening`, `target lock`, `antechamber`, `endgame`, `markets`, `macro`, `news`)."
        : "Jump main Credenza workspace (`portfolio`, `target lock`, `antechamber`, `briefcase`, `chef`, `chronicle`).",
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

export const TASK_APP_TAGS: Array<{ id: string; label: string }> =
  import.meta.env.VITE_ALPHA_STANDALONE === "true"
    ? ALL_TASK_APP_TAGS.filter((t) => t.id === "" || t.id === "alpha" || t.id === "home")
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

  return [
    { label: "Morning Brief", prompt: "Good morning, Metis" },
    { label: "Day Wrap", prompt: "How was our day, Metis?" },
    { label: "Open tasks", prompt: "/tasks" },
    { label: "25m Timer", prompt: "/timer 25m Focus" },
  ];
}
