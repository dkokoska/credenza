import type {
  MetisActionCard,
  MetisArcadeResponse,
  MetisArcadeSession,
  MetisChatResponse,
  MetisConfig,
  MetisDeskPadState,
  MetisDeskTimerState,
  MetisMemory,
  MetisPendingAction,
  MetisPhrase,
  MetisSpeedMode,
  MetisStateResponse,
  MetisStreamEvent,
  MetisTask,
  MetisTaskRollupSummary,
  MetisThreadMessage,
  MetisThreadSummary,
  MetisToolStep,
} from "../../core/metis/types";
import {
  type DemoParsedRequest,
  loadSlice,
  nextNumericId,
  nowIso,
  saveSlice,
} from "../demoStore";

interface MetisDemoState {
  config: MetisConfig;
  timer: MetisDeskTimerState;
  desk_pad: MetisDeskPadState;
  desk_pad_notes?: Array<{
    id: number;
    title: string;
    content: string;
    char_count: number;
    line_count: number;
    created_at: string;
    updated_at: string;
  }>;
  pending_actions: MetisPendingAction[];
  nudges: Array<{
    id: number;
    dedup_key: string;
    category: string;
    severity: string;
    title: string;
    body: string;
    action_hash: string;
    read: boolean;
    spoken: boolean;
    dismissed: boolean;
    thread_id: number | null;
    delivered_channels: string;
    user_rating?: number | null;
    created_at: string;
  }>;
  memories: MetisMemory[];
  tasks: MetisTask[];
  phrases: MetisPhrase[];
  threads: MetisThreadSummary[];
  messages: Record<number, MetisThreadMessage[]>;
  active_game: MetisArcadeSession | null;
}

function buildInitialMetisState(): MetisDemoState {
  const now = nowIso();
  const in2h = new Date(Date.now() + 2 * 3600_000).toISOString();
  const in24h = new Date(Date.now() + 24 * 3600_000).toISOString();
  const isBriefcaseDemo = import.meta.env.VITE_BRIEFCASE_STANDALONE === "true";
  const isAlphaDemo = import.meta.env.VITE_ALPHA_STANDALONE === "true";

  const tasks: MetisTask[] = isBriefcaseDemo
    ? [
        {
          id: 1,
          title: "Review Red Sea maritime transit & GPS jamming dossier",
          notes: "Compare escort tempo against prior 7-day baseline",
          status: "open",
          kind: "reminder",
          due_at: in2h,
          is_overdue: false,
          priority: 1,
          app_tag: "briefcase",
          recurrence: "",
          pinned_today: true,
          notified_at: null,
          completed_at: null,
          source: "demo",
          created_at: now,
          updated_at: now,
        },
        {
          id: 2,
          title: "Check Indo-Pacific subsea cable & seismic watch alerts",
          notes: "Verify Luzon Strait corridor latency telemetry",
          status: "open",
          kind: "todo",
          due_at: null,
          is_overdue: false,
          priority: 2,
          app_tag: "briefcase",
          recurrence: "",
          pinned_today: true,
          notified_at: null,
          completed_at: null,
          source: "demo",
          created_at: now,
          updated_at: now,
        },
      ]
    : isAlphaDemo
    ? [
        {
          id: 1,
          title: "Review NVDA vs MSFT custom price target assumptions in Target Lock",
          notes: "Compare Street consensus against conservative FCF multiples",
          status: "open",
          kind: "reminder",
          due_at: in2h,
          is_overdue: false,
          priority: 1,
          app_tag: "alpha",
          recurrence: "",
          pinned_today: true,
          notified_at: null,
          completed_at: null,
          source: "demo",
          created_at: now,
          updated_at: now,
        },
        {
          id: 2,
          title: "Check COST & ASML Antechamber buy-zone strike levels",
          notes: "Verify margin-of-safety hurdle before staging tranche",
          status: "open",
          kind: "todo",
          due_at: null,
          is_overdue: false,
          priority: 2,
          app_tag: "alpha",
          recurrence: "",
          pinned_today: true,
          notified_at: null,
          completed_at: null,
          source: "demo",
          created_at: now,
          updated_at: now,
        },
      ]
    : [
    {
      id: 1,
      title: "Review NVDA vs MSFT custom price target assumptions in Target Lock",
      notes: "Compare Street consensus against conservative FCF multiples",
      status: "open",
      kind: "reminder",
      due_at: in2h,
      is_overdue: false,
      priority: 1,
      app_tag: "alpha",
      recurrence: "",
      pinned_today: true,
      notified_at: null,
      completed_at: null,
      source: "demo",
      created_at: now,
      updated_at: now,
    },
    {
      id: 2,
      title: "Marinate wild salmon with white miso & ginger before dinner",
      notes: "Chef Meal Plan · Tonight 6:15 PM",
      status: "open",
      kind: "reminder",
      due_at: in24h,
      is_overdue: false,
      priority: 2,
      app_tag: "chef",
      recurrence: "weekly",
      pinned_today: true,
      notified_at: null,
      completed_at: null,
      source: "demo",
      created_at: now,
      updated_at: now,
    },
    {
      id: 3,
      title: "Try Parlor 5-letter Wordle or Sidequest Atlas pins",
      notes: "",
      status: "open",
      kind: "todo",
      due_at: null,
      is_overdue: false,
      priority: 3,
      app_tag: "parlor",
      recurrence: "",
      pinned_today: false,
      notified_at: null,
      completed_at: null,
      source: "demo",
      created_at: now,
      updated_at: now,
    },
  ];

  const memories: MetisMemory[] = isBriefcaseDemo
    ? [
        {
          id: 1,
          category: "analysis_rule",
          title: "Corroborate Before Escalating",
          content: "Cross-check single-source OSINT claims against GDELT, ADS-B telemetry, physical hazards, or prediction odds before upgrading threat posture.",
          importance: 9,
          pinned: true,
          source: "seed",
          created_at: now,
          updated_at: now,
        },
        {
          id: 2,
          category: "watch_focus",
          title: "Chokepoint & Telemetry Priority",
          content: "Track Bab el-Mandeb, Strait of Hormuz, Luzon Strait subsea links, and persistent GNSS degradation clusters.",
          importance: 8,
          pinned: true,
          source: "seed",
          created_at: now,
          updated_at: now,
        },
      ]
    : isAlphaDemo
    ? [
        {
          id: 1,
          category: "investing_rule",
          title: "Barbell Cash Buffer",
          content: "Keep $150,000 permanent cash reserve untouched outside staged equity buys (demo profile).",
          importance: 9,
          pinned: true,
          source: "playbook",
          created_at: now,
          updated_at: now,
        },
        {
          id: 2,
          category: "investing_rule",
          title: "Minimum Entry Hurdles",
          content: "Require >= 18% upside to model base target and >= 1.75x reward/risk asymmetry before full-size entry.",
          importance: 8,
          pinned: true,
          source: "playbook",
          created_at: now,
          updated_at: now,
        },
      ]
    : [
    {
      id: 1,
      category: "playbook",
      title: "Barbell Cash Buffer",
      content: "Keep $150,000 permanent cash reserve untouched outside staged equity buys (demo profile).",
      importance: 9,
      pinned: true,
      source: "playbook",
      created_at: now,
      updated_at: now,
    },
    {
      id: 2,
      category: "playbook",
      title: "Minimum Entry Hurdles",
      content: "Require >= 18% upside to model base target and >= 1.75x reward/risk asymmetry before full-size entry.",
      importance: 8,
      pinned: true,
      source: "playbook",
      created_at: now,
      updated_at: now,
    },
    {
      id: 3,
      category: "preference",
      title: "Kitchen Weeknight Budget",
      content: "Prefer 20–30 minute high-protein skillet or pasta dinners on Monday–Thursday.",
      importance: 6,
      pinned: false,
      source: "demo",
      created_at: now,
      updated_at: now,
    },
  ];

  const threads: MetisThreadSummary[] = [
    {
      id: 1,
      app_id: "metis",
      title: isBriefcaseDemo
        ? "Welcome to Briefcase Demo"
        : isAlphaDemo
        ? "Welcome to Alpha Demo"
        : "Welcome to Credenza Demo",
      message_count: 2,
      created_at: now,
      updated_at: now,
    },
  ];

  const messages: Record<number, MetisThreadMessage[]> = {
    1: isBriefcaseDemo
      ? [
          {
            id: 1,
            thread_id: 1,
            role: "user",
            content: "Give me a crisp Briefcase theater pulse.",
            tool_steps: [],
            cards: [],
            model: "",
            created_at: now,
          },
          {
            id: 2,
            thread_id: 1,
            role: "assistant",
            content:
              "Good morning! I'm **Metis**, your Briefcase AI Assistant (running here in client-side Demo Mode).\n\n- **Red Sea & Bab el-Mandeb:** High watch (74/100) — converging maritime dispatches, GNSS jamming cluster, and patrol flights.\n- **Active Dossiers:** 2 open cases pinned with evidence & analyst notes.\n- **Try typing:** `/todo Review Luzon subsea report !p1 #briefcase *` or `Give me a crisp Briefcase theater pulse.`",
            tool_steps: [
              { tool: "briefcase_pulse", status: "ok", summary: "Checked 4 demo theaters & convergence alerts", duration_ms: 28 },
              { tool: "dossiers_scan", status: "ok", summary: "Loaded 2 active investigation cases", duration_ms: 19 },
            ],
            cards: [
              { id: "bc1", title: "Open Command Map", subtitle: "Inspect tactical corridors, air tracks & jamming", badge: "MAP", action_hash: "#/sitroom/map" },
              { id: "bc2", title: "Open Investigation Dossiers", subtitle: "Review Red Sea & Indo-Pacific case files", badge: "DOSSIERS", action_hash: "#/sitroom/desk?tab=dossiers" },
            ],
            quick_replies: ["Give me a crisp Briefcase theater pulse.", "What are my open tasks?", "/tasks"],
            model: "briefcase-demo-metis",
            created_at: now,
          },
        ]
      : isAlphaDemo
      ? [
          {
            id: 1,
            thread_id: 1,
            role: "user",
            content: "Good morning, Metis",
            tool_steps: [],
            cards: [],
            model: "",
            created_at: now,
          },
          {
            id: 2,
            thread_id: 1,
            role: "assistant",
            content:
              "Good morning! I'm **Metis**, your Alpha AI Investment Mentor (running here in client-side Demo Mode).\n\n- **Portfolio:** Your synthetic portfolio holds 7 positions with MSFT & COST hovering near Pre-Buy strike levels.\n- **Try typing:** `Stress-test buying 10 shares of NVDA against my investing rules.` or `/playbook`.",
            tool_steps: [
              { tool: "alpha_playbook_check", status: "ok", summary: "Loaded 7 sample holdings & Pre-Buy targets", duration_ms: 35 },
            ],
            cards: [
              { id: "c1", title: "Open Alpha Portfolio", subtitle: "Inspect barbell cash & position sleeves", badge: "ALPHA", action_hash: "#/portfolio" },
              { id: "c2", title: "Open Target Lock Studio", subtitle: "Adjust multiples & margin of safety live", badge: "TARGET", action_hash: "#/pt-builder/NVDA" },
            ],
            quick_replies: ["Stress-test buying NVDA", "/playbook", "/strikes"],
            model: "alpha-demo-metis",
            created_at: now,
          },
        ]
      : [
      {
        id: 1,
        thread_id: 1,
        role: "user",
        content: "Good morning, Metis",
        tool_steps: [],
        cards: [],
        model: "",
        created_at: now,
      },
      {
        id: 2,
        thread_id: 1,
        role: "assistant",
        content:
          "Good morning! I'm **Metis**, your suite-wide Chief of Staff (running here in client-side Demo Mode).\n\n- **Alpha:** Your synthetic portfolio holds 7 positions with MSFT & COST hovering near Pre-Buy strike levels.\n- **Briefcase:** Maritime shipping watch stays Elevated while domestic conditions remain calm.\n- **Try typing:** `new reminder - \"check LLY earnings date\"` or `Stress-test buying 10 shares of NVDA against my investing rules.`",
        tool_steps: [
          { tool: "alpha_playbook_check", status: "ok", summary: "Loaded 7 sample holdings & Pre-Buy targets", duration_ms: 35 },
          { tool: "briefcase_pulse", status: "ok", summary: "Checked theater risk & domestic alerts", duration_ms: 28 },
        ],
        cards: [
          { id: "c1", title: "Open Alpha Portfolio", subtitle: "Inspect barbell cash & position sleeves", badge: "ALPHA", action_hash: "#/portfolio" },
          { id: "c2", title: "Open Target Lock Studio", subtitle: "Adjust multiples & margin of safety live", badge: "TARGET", action_hash: "#/pt-builder/NVDA" },
        ],
        quick_replies: ["What are my Top 3 tasks?", "Which Antechamber setups are close?", "Give me a Briefcase pulse"],
        model: "credenza-demo-metis",
        created_at: now,
      },
    ],
  };

  const phrases: MetisPhrase[] = isBriefcaseDemo
    ? [
        { id: 1, label: "Morning Brief", prompt: "Good morning, Metis", app_scope: "all", sort_order: 10, created_at: now, updated_at: now },
        { id: 2, label: "Day Wrap", prompt: "How was our day, Metis?", app_scope: "all", sort_order: 20, created_at: now, updated_at: now },
        { id: 3, label: "My Tasks Today", prompt: "/tasks", app_scope: "all", sort_order: 30, created_at: now, updated_at: now },
        { id: 4, label: "Briefcase Pulse", prompt: "Give me a crisp Briefcase theater pulse.", app_scope: "briefcase", sort_order: 40, created_at: now, updated_at: now },
        { id: 5, label: "Open Dossiers", prompt: "Review my active investigation dossiers.", app_scope: "briefcase", sort_order: 50, created_at: now, updated_at: now },
      ]
    : isAlphaDemo
    ? [
        { id: 1, label: "Morning Brief", prompt: "Good morning, Metis", app_scope: "all", sort_order: 10, created_at: now, updated_at: now },
        { id: 2, label: "Day Wrap", prompt: "How was our day, Metis?", app_scope: "all", sort_order: 20, created_at: now, updated_at: now },
        { id: 3, label: "My Tasks Today", prompt: "/tasks", app_scope: "all", sort_order: 30, created_at: now, updated_at: now },
        { id: 4, label: "Stress-Test Trade", prompt: "Stress-test buying ", app_scope: "alpha", sort_order: 40, created_at: now, updated_at: now },
        { id: 5, label: "Antechamber Check", prompt: "Which Antechamber setups are closest to strike price?", app_scope: "alpha", sort_order: 50, created_at: now, updated_at: now },
        { id: 6, label: "Playbook Audit", prompt: "/playbook", app_scope: "alpha", sort_order: 60, created_at: now, updated_at: now },
      ]
    : [
    { id: 1, label: "Morning Brief", prompt: "Good morning, Metis", app_scope: "all", sort_order: 10, created_at: now, updated_at: now },
    { id: 2, label: "Day Wrap", prompt: "How was our day, Metis?", app_scope: "all", sort_order: 20, created_at: now, updated_at: now },
    { id: 3, label: "My Tasks Today", prompt: "/tasks", app_scope: "all", sort_order: 30, created_at: now, updated_at: now },
    { id: 4, label: "Stress-Test Trade", prompt: "Stress-test buying ", app_scope: "alpha", sort_order: 40, created_at: now, updated_at: now },
    { id: 5, label: "Antechamber Check", prompt: "Which Antechamber setups are closest to strike price?", app_scope: "alpha", sort_order: 50, created_at: now, updated_at: now },
    { id: 6, label: "Briefcase Pulse", prompt: "Give me a crisp Briefcase theater pulse.", app_scope: "briefcase", sort_order: 60, created_at: now, updated_at: now },
    { id: 7, label: "Tonight's Dinner", prompt: "What's on tonight's Chef dinner plan?", app_scope: "chef", sort_order: 70, created_at: now, updated_at: now },
  ];

  return {
    config: {
      enabled: true,
      voice: "Aoede",
      wake_word_default_on: false,
      auto_sleep_silence_sec: 12,
      chime_enabled: false,
      spoken_desk_alerts: false,
      quiet_hours_enabled: true,
      quiet_hours_start: 22,
      quiet_hours_end: 7,
      quiet_hours_flash_mode: "silent",
      proactive_morning_brief: true,
      morning_brief_hour: 7,
      proactive_close_wrap: true,
      close_wrap_hour: 16,
      proactive_prebuy_alerts: true,
      proactive_holding_alerts: true,
      proactive_sports_alerts: false,
      proactive_email_morning_digest: false,
      telegram_nudge_filter: "high_and_briefs",
      reply_style: "crisp",
      web_search_enabled: true,
      gmail_enabled: false,
      gmail_auth_mode: "oauth2",
      gmail_address: "",
      gmail_app_password_configured: false,
      gmail_app_password_masked: "",
      gmail_client_id: "",
      gmail_client_secret_configured: false,
      gmail_client_secret_masked: "",
      gmail_oauth_connected: false,
      telegram_enabled: false,
      telegram_bot_token_configured: false,
      telegram_bot_token_masked: "",
      telegram_bot_username: "",
      telegram_allowed_chat_id: "",
      telegram_chat_label: "",
    },
    timer: {
      status: "idle",
      duration_sec: 1500,
      remaining_ms: 1500_000,
      remaining_formatted: "25:00",
      ends_at_epoch_ms: null,
      label: "Focus Sprint",
      muted: false,
      run_id: 1,
      notified_done: false,
      version: 1,
      updated_at: now,
    },
    desk_pad: {
      content: isBriefcaseDemo
        ? "Demo Analyst Scratchpad:\n- Check Red Sea convoy escort reports\n- Track Luzon subsea cable latency"
        : isAlphaDemo
        ? "Demo Alpha Scratchpad:\n- Check MSFT Target Lock DCF/FCF weights\n- Review COST Antechamber strike"
        : "Demo Desk Scratchpad:\n- Check MSFT Target Lock DCF/FCF weights\n- Pick up fresh ginger for tonight's salmon",
      version: 1,
      updated_at: now,
      updated_by: "user",
    },
    pending_actions: [],
    nudges: isBriefcaseDemo
      ? [
          {
            id: 1,
            dedup_key: "demo-sitroom-watch-1",
            category: "sitroom_watch",
            severity: "high",
            title: "Red Sea Watch: Bab el-Mandeb Escort Tempo",
            body: "3 converging streams (RSS High/Crit, GPS Jamming, Mil Air) elevated over prior baseline.",
            action_hash: "#/sitroom/desk",
            read: false,
            spoken: false,
            dismissed: false,
            thread_id: 1,
            delivered_channels: "ui",
            created_at: now,
          },
        ]
      : [
          {
            id: 1,
            dedup_key: "demo-prebuy-1",
            category: "prebuy",
            severity: "info",
            title: "2 Pre-Buy setups near strike",
            body: "MSFT ($438.20) and COST ($912.50) sit within 1.5% of staged demo entry targets.",
            action_hash: "#/prebuy",
            read: false,
            spoken: false,
            dismissed: false,
            thread_id: 1,
            delivered_channels: "ui",
            created_at: now,
          },
        ],
    memories,
    tasks,
    phrases,
    threads,
    messages,
    active_game: null,
  };
}

function getMetisState(): MetisDemoState {
  return loadSlice("metis", buildInitialMetisState);
}

function saveMetisState(st: MetisDemoState): void {
  saveSlice("metis", st);
}

function formatTimerRemaining(ms: number): string {
  const sec = Math.max(0, Math.ceil(ms / 1000));
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function buildTaskSummary(tasks: MetisTask[]): MetisTaskRollupSummary {
  const open = tasks.filter((t) => t.status === "open");
  const overdue = open.filter((t) => t.is_overdue);
  const todos = open.filter((t) => t.kind === "todo" || !t.due_at);
  const dueToday = open.filter((t) => t.due_at && !t.is_overdue);
  const pinned = open.filter((t) => t.pinned_today).slice(0, 3);
  const topThree: MetisTask[] = [];
  const seen = new Set<number>();
  for (const list of [pinned, overdue, dueToday, open]) {
    for (const item of list) {
      if (seen.has(item.id)) continue;
      seen.add(item.id);
      topThree.push(item);
      if (topThree.length >= 3) break;
    }
    if (topThree.length >= 3) break;
  }
  return {
    open_count: open.length,
    overdue_count: overdue.length,
    due_today_count: dueToday.length,
    upcoming_count: 0,
    todo_count: todos.length,
    pinned_today_count: pinned.length,
    pinned_today_items: pinned,
    top_three_items: topThree,
    overdue_items: overdue,
    due_today_items: dueToday,
    upcoming_items: [],
    todos,
  };
}

function buildMetisReply(
  st: MetisDemoState,
  rawMessage: string
): { reply: string; tool_steps: MetisToolStep[]; cards: MetisActionCard[]; quick_replies: string[] } {
  const text = rawMessage.trim();
  const lower = text.toLowerCase();

  // Zero-LLM slash command demo handlers
  if (lower.startsWith("/")) {
    const m = text.match(/^\/([a-zA-Z]+)(?:\s+(.*))?$/);
    const cmd = m ? m[1].toLowerCase() : "";
    const arg = (m?.[2] || "").trim();
    if (cmd === "tasks" || cmd === "todos") {
      const openList = st.tasks.filter((t) => t.status === "open").slice(0, 6);
      return {
        reply: `**${openList.length} open demo tasks** — check off, star Top 3, or snooze right here:`,
        tool_steps: [{ tool: "manage_tasks", status: "ok", summary: `Listed ${openList.length} open tasks`, duration_ms: 4 }],
        cards: openList.map((t) => ({
          id: `metis-task-${t.id}`,
          kind: "task",
          task_id: t.id,
          task: t,
          title: t.pinned_today ? "Top 3 Focus ★" : "Open Task",
          subtitle: t.title,
          badge: `P${t.priority ?? 2}`,
          action_hash: "#/companion",
        })),
        quick_replies: ["/todo Check COST strike * #alpha", "/timer 25m Focus", "Good morning, Metis"],
      };
    }
    if ((cmd === "todo" || cmd === "remind") && arg) {
      const cleanTitle = arg.replace(/!p[123]|#[a-z0-9_-]+|\*|--pin|every\s+(?:daily|weekdays|weekly)|@\s*.+$/gi, "").trim() || arg;
      const t: MetisTask = {
        id: nextNumericId(st.tasks, 1),
        title: cleanTitle,
        notes: "",
        status: "open",
        kind: cmd === "remind" || arg.includes("@") ? "reminder" : "todo",
        due_at: cmd === "remind" || arg.includes("@") ? new Date(Date.now() + 3600_000).toISOString() : null,
        is_overdue: false,
        priority: /!p1/i.test(arg) ? 1 : /!p3/i.test(arg) ? 3 : 2,
        app_tag: (arg.match(/#([a-z0-9_-]+)/i)?.[1] || "").toLowerCase(),
        recurrence: (arg.match(/every\s+(daily|weekdays|weekly)/i)?.[1] || "").toLowerCase(),
        pinned_today: /(\*|--pin)/i.test(arg),
        notified_at: null,
        completed_at: null,
        source: "slash",
        created_at: nowIso(),
        updated_at: nowIso(),
      };
      st.tasks.unshift(t);
      return {
        reply: `Saved **#${t.id}**: *"${t.title}"* (P${t.priority}${t.pinned_today ? " · Top 3 ★" : ""}).`,
        tool_steps: [{ tool: "manage_tasks", status: "ok", summary: `Saved task #${t.id}`, duration_ms: 4 }],
        cards: [{ id: `metis-task-${t.id}`, kind: "task", task_id: t.id, task: t, title: "Task Saved", subtitle: t.title, badge: `P${t.priority}`, action_hash: "#/companion" }],
        quick_replies: ["/tasks", "What are my Top 3 tasks?", "Add another /todo"],
      };
    }
    if (cmd === "timer") {
      st.timer.status = lower.includes("pause") ? "paused" : lower.includes("reset") ? "idle" : "running";
      return {
        reply: `Desk Timer is **${st.timer.status}** (${st.timer.remaining_formatted}).`,
        tool_steps: [{ tool: "desk_timer", status: "ok", summary: `Timer ${st.timer.status}`, duration_ms: 3 }],
        cards: [],
        quick_replies: ["/timer pause", "/timer reset", "/tasks"],
      };
    }
    if (cmd === "pad") {
      if (arg) {
        st.desk_pad.content = [st.desk_pad.content, arg].filter(Boolean).join("\n");
        st.desk_pad.version += 1;
      }
      return {
        reply: arg ? `Added to **Desk Pad**: "${arg}"` : `**Desk Pad:**\n${st.desk_pad.content}`,
        tool_steps: [{ tool: "manage_desk_pad", status: "ok", summary: "Updated Desk Pad", duration_ms: 3 }],
        cards: [],
        quick_replies: ["/go companion", "/tasks", "Good morning, Metis"],
      };
    }
    if (cmd === "help") {
      return {
        reply: "**Metis Slash Commands:** `/todo <title>`, `/remind <title> @ <when>`, `/done <id|title>`, `/tasks`, `/check <TICKER>`, `/playbook`, `/strikes`, `/swap <BUY> [from <SELL>] [$amt]`, `/timer 25m [label]`, `/pad <note>`, `/go <screen>`.",
        tool_steps: [],
        cards: [],
        quick_replies: ["/tasks", "/playbook", "/strikes", "/timer 25m Focus"],
      };
    }
    if (cmd === "done") {
      const q = arg.replace(/^#/, "").trim().toLowerCase();
      const target = st.tasks.find(
        (t) =>
          t.status === "open" &&
          (String(t.id) === q || (q && t.title.toLowerCase().includes(q)))
      );
      if (!target) {
        return {
          reply: q ? `No open task matched "${arg}". Run \`/tasks\` to view open IDs.` : "Usage: `/done <task id or title>`",
          tool_steps: [],
          cards: [],
          quick_replies: ["/tasks", "/todo "],
        };
      }
      target.status = "done";
      target.completed_at = nowIso();
      target.updated_at = nowIso();
      return {
        reply: `Marked **#${target.id}** done: "${target.title}".`,
        tool_steps: [{ tool: "manage_tasks", status: "ok", summary: `Completed task #${target.id}`, duration_ms: 4 }],
        cards: [{ id: `metis-task-${target.id}`, kind: "task", task_id: target.id, task: target, title: "Completed ✓", subtitle: target.title, badge: "Done", action_hash: "#/companion" }],
        quick_replies: ["/tasks", "/todo "],
      };
    }
    if (cmd === "check") {
      const sym = (arg.split(/\s+/)[0] || "NVDA").replace(/^\$/, "").toUpperCase();
      return {
        reply:
          `**${sym} (Demo Instant Check):** Spot near Target Lock range with **+19%+ Model Upside** and **>=1.8x Asymmetry R/R**.\n` +
          `- **Playbook Hurdle:** Clears default **18% upside / 1.75x R/R** threshold\n` +
          `- **No-Fly Screen:** Clear in Demo Mode`,
        tool_steps: [{ tool: "query_alpha_and_endgame", status: "ok", summary: `Checked ${sym}`, duration_ms: 5 }],
        cards: [
          { id: `check-${sym}`, title: `${sym} Detail`, subtitle: "View quant breakdown & charts", badge: "Stock", action_hash: `#/stock/${sym}` },
          { id: `swap-${sym}`, title: `Open Swap Simulator (${sym})`, subtitle: "Simulate funding from existing holding", badge: "Swap Sim", action_hash: `#/portfolio?swap_buy=${sym}` },
        ],
        quick_replies: [`/swap ${sym}`, `Stress-test buying ${sym}`, "/playbook"],
      };
    }
    if (cmd === "playbook") {
      return {
        reply:
          "**Playbook Live Guardrails Audit (Demo):**\n" +
          "- **Holdings Cap:** `7 / 19` positions (Well below cap)\n" +
          "- **Barbell Cash:** `$162,450` total (`$12,450` deployable above `$150,000` safety buffer)\n" +
          "- **Overweights / Dust / No-Fly:** Clear across active demo holdings.",
        tool_steps: [{ tool: "query_alpha_and_endgame", status: "ok", summary: "Audited Demo Playbook compliance", duration_ms: 5 }],
        cards: [
          { id: "pb-port", title: "Portfolio", subtitle: "7 / 19 holdings · Guardrails Clear", badge: "Portfolio", action_hash: "#/portfolio" },
          { id: "pb-rules", title: "Edit Playbook Rules", subtitle: "Caps, hurdles & No-Fly list", badge: "Playbook", action_hash: "#/settings?section=playbook" },
        ],
        quick_replies: ["/strikes", "/check COST", "/swap COST from XOM $12000"],
      };
    }
    if (cmd === "strikes") {
      return {
        reply:
          "**Antechamber Strike Watch (Demo):**\n" +
          "- **COST** [IN ZONE] `$912.50` vs strike `$915.00` (-0.3%)\n" +
          "- **ASML** [NEAR] `$748.00` vs strike `$735.00` (+1.8%)\n" +
          "- **NEE** [IN ZONE] `$78.40` vs strike `$79.00` (-0.8%)",
        tool_steps: [{ tool: "query_alpha_and_endgame", status: "ok", summary: "Checked Demo Antechamber strikes", duration_ms: 5 }],
        cards: [
          { id: "st-cost", title: "Swap Sim -> COST", subtitle: "In Buy Zone · $12,000 planned", badge: "Swap Sim", action_hash: "#/portfolio?swap_buy=COST&swap_amt=12000" },
        ],
        quick_replies: ["/check COST", "/swap COST", "/playbook"],
      };
    }
    if (cmd === "swap") {
      const mFrom = arg.match(/\b(?:from|for|vs|out)\s+\$?([A-Za-z]{1,6})/i);
      const sellSym = mFrom ? mFrom[1].toUpperCase() : "XOM";
      const buyTok = arg.replace(/\b(?:from|for|vs|out)\s+\$?[A-Za-z]{1,6}/i, "").replace(/\$?\d[\d,]*k?/gi, "").trim().split(/\s+/)[0];
      const buySym = (buyTok || "COST").replace(/^\$/, "").toUpperCase();
      return {
        reply:
          `**Swap Preview — Buy ${buySym} · Exit ${sellSym} (Demo):**\n` +
          `- **Holdings:** One-In / One-Out keeps count neutral under **19-stock cap**\n` +
          `- Click below to fine-tune shares or partial trim inside the interactive Swap Simulator.`,
        tool_steps: [{ tool: "query_alpha_and_endgame", status: "ok", summary: `Simulated ${buySym} swap`, duration_ms: 5 }],
        cards: [
          { id: `demo-swap-${buySym}`, title: `Open Swap Simulator (${buySym})`, subtitle: `Paired with ${sellSym} exit`, badge: "Swap Sim", action_hash: `#/portfolio?swap_buy=${buySym}&swap_sell=${sellSym}&swap_amt=12000` },
        ],
        quick_replies: [`/check ${buySym}`, "/playbook", "/strikes"],
      };
    }
  }

  // Check zero-LLM style reminder syntax: `new reminder - "..."` or `remind me ...`
  const remMatch = text.match(/^(?:new\s+reminder|add\s+reminder|todo|remind\s+me(?:\s+to)?)\s*[-:]?\s*["']?(.+?)["']?$/i);
  if (remMatch && remMatch[1]?.trim()) {
    const title = remMatch[1].trim();
    const t: MetisTask = {
      id: nextNumericId(st.tasks, 1),
      title,
      notes: "Created in Demo Mode",
      status: "open",
      kind: lower.startsWith("todo") ? "todo" : "reminder",
      due_at: lower.startsWith("todo") ? null : new Date(Date.now() + 3600_000).toISOString(),
      is_overdue: false,
      priority: 2,
      app_tag: "",
      recurrence: "",
      pinned_today: false,
      notified_at: null,
      completed_at: null,
      source: "metis_chat",
      created_at: nowIso(),
      updated_at: nowIso(),
    };
    st.tasks.unshift(t);
    return {
      reply: `Saved **${t.kind === "todo" ? "To-Do" : "Reminder"}**: *"${title}"*.\n\nIt now appears in your Metis Tasks tab and Chronicle.`,
      tool_steps: [{ tool: "manage_tasks", status: "ok", summary: `Created task #${t.id}: ${title}`, duration_ms: 18 }],
      cards: [{ id: `metis-task-${t.id}`, kind: "task", task_id: t.id, task: t, title, subtitle: "Added to Demo Tasks", badge: "P2", action_hash: "#/companion" }],
      quick_replies: ["/tasks", "Pin to Top 3", "Add another /todo"],
    };
  }

  if (lower.includes("morning") || lower.includes("how was our day") || lower.includes("brief") || lower.includes("pulse") || lower.includes("dossier")) {
    if (import.meta.env.VITE_BRIEFCASE_STANDALONE === "true") {
      return {
        reply:
          "### Briefcase Pulse (Demo Snapshot)\n\n" +
          "- **Red Sea & Bab el-Mandeb:** High (74/100) — converging maritime dispatches, GNSS jamming cluster, and escort patrol tracks.\n" +
          "- **Eastern Europe & Black Sea:** High (68/100) — steady grain loadings with routine air alerts.\n" +
          "- **Active Dossiers:** 2 open cases pinned with evidence & analyst notes.\n" +
          `- **Tasks:** You have **${st.tasks.filter((t) => t.status === "open").length}** open reminders/to-dos.`,
        tool_steps: [
          { tool: "briefcase_sitrep", status: "ok", summary: "Pulled theater risk deltas & convergence alerts", duration_ms: 31 },
          { tool: "dossiers_scan", status: "ok", summary: "Checked 2 active investigation cases", duration_ms: 19 },
        ],
        cards: [
          { id: "map", title: "Open Command Map", subtitle: "View overlays, air tracks & jamming rings", badge: "MAP", action_hash: "#/sitroom/map" },
          { id: "dos", title: "Open Investigation Dossiers", subtitle: "Review pinned evidence & AI briefs", badge: "DOSSIERS", action_hash: "#/sitroom/desk?tab=dossiers" },
        ],
        quick_replies: ["Give me a crisp Briefcase theater pulse.", "/tasks", "Review open dossiers"],
      };
    }
    if (import.meta.env.VITE_ALPHA_STANDALONE === "true") {
      return {
        reply:
          "### Alpha Pulse (Demo Snapshot)\n\n" +
          "- **Portfolio:** 7 sample positions (~$339K equities + $162K cash, well above your $150K safety buffer). Top Antechamber watch: **MSFT** and **COST** near strike.\n" +
          `- **Tasks:** You have **${st.tasks.filter((t) => t.status === "open").length}** open reminders/to-dos.`,
        tool_steps: [
          { tool: "alpha_portfolio_pulse", status: "ok", summary: "Checked holdings, cash buffer & Antechamber targets", duration_ms: 44 },
        ],
        cards: [
          { id: "portfolio", title: "Open Alpha Portfolio", subtitle: "Review sleeves & barbell cash", badge: "ALPHA", action_hash: "#/portfolio" },
          { id: "prebuy", title: "Open Antechamber", subtitle: "Review buy-zone strike levels", badge: "STRIKES", action_hash: "#/prebuy" },
        ],
        quick_replies: ["Stress-test buying NVDA", "/playbook", "/strikes"],
      };
    }
    return {
      reply:
        "### Suite Pulse (Demo Snapshot)\n\n" +
        "- **Alpha:** 7 sample positions (~$339K equities + $162K cash, well above your $150K safety buffer). Top Antechamber watch: **MSFT** and **COST** near strike.\n" +
        "- **Briefcase:** Bab el-Mandeb corridor delays remain elevated; U.S. domestic alert level calm.\n" +
        "- **Chef:** Tonight's plan features **Miso Butter Seared Salmon** (20 min).\n" +
        `- **Tasks:** You have **${st.tasks.filter((t) => t.status === "open").length}** open reminders/to-dos.`,
      tool_steps: [
        { tool: "alpha_portfolio_pulse", status: "ok", summary: "Checked holdings, cash buffer & Antechamber targets", duration_ms: 44 },
        { tool: "briefcase_sitrep", status: "ok", summary: "Pulled theater risk deltas", duration_ms: 31 },
      ],
      cards: [
        { id: "chronicle", title: "Open The Credenza Chronicle", subtitle: "Full cross-suite front page briefing", badge: "FRONT PAGE", action_hash: "#/briefing" },
        { id: "portfolio", title: "Open Alpha Portfolio", subtitle: "Review sleeves & barbell cash", badge: "ALPHA", action_hash: "#/portfolio" },
      ],
      quick_replies: ["Stress-test buying NVDA", "/tasks", "Which Antechamber setups are close?"],
    };
  }

  if (lower.includes("stress-test") || lower.includes("nvda") || lower.includes("msft") || lower.includes("buy") || lower.includes("rules")) {
    const symMatch = text.toUpperCase().match(/\b(NVDA|MSFT|GOOG|AVGO|LLY|JPM|COST|ASML|AMZN|META|V|XOM|UNH|NEE)\b/);
    const sym = symMatch ? symMatch[1] : "NVDA";
    return {
      reply:
        `### Socratic Playbook Stress-Test · ${sym}\n\n` +
        `Checked **${sym}** against your **Demo Investor Playbook** hurdles:\n` +
        `1. **Barbell Cash Reserve:** \$162.4K cash vs. \$150K permanent floor leaves **\$12.4K deployable cash** — stay sizing-disciplined.\n` +
        `2. **Hurdle Check:** Verify model upside ≥ **18%** and asymmetry R/R ≥ **1.75x** in Target Lock before committing full tranche size.\n` +
        `3. **Sector Cap & Beta:** Tech/Semis sit near **34%** of equities (close to the **35%** sector cap). Consider staging via a **1/3 Starter** or trimming an overextended core holding first.`,
      tool_steps: [
        { tool: "playbook_hurdles_eval", status: "ok", summary: `Evaluated ${sym} sizing & sector cap`, duration_ms: 52 },
        { tool: "pt_builder_lookup", status: "ok", summary: `Checked bear/base/bull asymmetry for ${sym}`, duration_ms: 29 },
      ],
      cards: [
        { id: "pt", title: `Tune ${sym} in Target Lock`, subtitle: "Test FCF & P/E multiples interactively", badge: "TARGET LOCK", action_hash: `#/pt-builder/${sym}` },
        { id: "pb", title: "Antechamber", subtitle: "Stage entry & stop guardrails", badge: "ANTECHAMBER", action_hash: "#/prebuy" },
      ],
      quick_replies: [`/remind Review ${sym} setup @ tomorrow 9am #alpha`, `Bull vs Bear on ${sym}`, "Compare cash buffer impact"],
    };
  }

  if (import.meta.env.VITE_BRIEFCASE_STANDALONE === "true") {
    return {
      reply:
        `Here is what I see in **Briefcase Demo** for *"${text}"*:\n\n` +
        `- 4 demo theaters, tactical corridors, ADS-B tracks, GPS jamming zones, Homeland Watch, and 2 active investigation dossiers are loaded.\n` +
        `- Tip: Press **/** for Quick Jump, **Ctrl+Shift+K** for the Metis Quick-Bar, or type \`/tasks\`.`,
      tool_steps: [{ tool: "briefcase_context_scan", status: "ok", summary: "Read active Briefcase demo state", duration_ms: 24 }],
      cards: [
        { id: "map", title: "Command Map", badge: "MAP", action_hash: "#/sitroom/map" },
        { id: "desk", title: "Situation Desk", badge: "DESK", action_hash: "#/sitroom/desk" },
      ],
      quick_replies: ["Give me a crisp Briefcase theater pulse.", "/tasks", "Review open dossiers"],
    };
  }

  if (import.meta.env.VITE_ALPHA_STANDALONE === "true") {
    return {
      reply:
        `Here is what I see in **Alpha Demo** for *"${text}"*:\n\n` +
        `- Your synthetic watchlist, portfolio sleeves, Target Lock studio, Pre-Buy Antechamber, and Endgame simulator are loaded.\n` +
        `- Tip: Try **Ctrl+Shift+K** for the Metis Quick-Bar, \`/playbook\`, or \`/strikes\`.`,
      tool_steps: [{ tool: "alpha_context_scan", status: "ok", summary: "Read active Alpha demo state", duration_ms: 24 }],
      cards: [
        { id: "alpha", title: "Explore Alpha", badge: "MARKETS", action_hash: "#/home" },
        { id: "pb", title: "Antechamber", badge: "STRIKES", action_hash: "#/prebuy" },
      ],
      quick_replies: ["Stress-test buying NVDA", "/playbook", "/strikes"],
    };
  }

  return {
    reply:
      `Here is what I see across your **Credenza Demo** session for *"${text}"*:\n\n` +
      `- All 9 apps (**Alpha**, **Briefcase**, **Bullpen**, **Chef**, **Darkroom**, **Parlor**, **Sidequest**, **Tube**, **Wayfinder**) are loaded with interactive synthetic sample data.\n` +
      `- Tip: Try **Ctrl+K** for the instant Quick-Bar or \`/tasks\` to check off reminders directly in chat.`,
    tool_steps: [{ tool: "suite_context_scan", status: "ok", summary: "Read active demo suite state", duration_ms: 24 }],
    cards: [
      { id: "alpha", title: "Explore Alpha", badge: "MARKETS", action_hash: "#/home" },
      { id: "sidequest", title: "Explore Sidequest Atlas", badge: "GAMES", action_hash: "#/sidequest/game" },
    ],
    quick_replies: ["Good morning, Metis", "/tasks", "Stress-test buying NVDA"],
  };
}

function appendChatTurn(
  st: MetisDemoState,
  payload: { message: string; thread_id?: number | null }
): MetisChatResponse {
  const clean = payload.message.trim();
  let tid = payload.thread_id ?? 0;
  let th = st.threads.find((t) => t.id === tid);
  if (!th) {
    tid = nextNumericId(st.threads, 1);
    th = {
      id: tid,
      app_id: "metis",
      title: clean.slice(0, 48) || "Demo Conversation",
      message_count: 0,
      created_at: nowIso(),
      updated_at: nowIso(),
    };
    st.threads.unshift(th);
    st.messages[tid] = [];
  }

  const msgs = st.messages[tid] || [];
  const userMsg: MetisThreadMessage = {
    id: nextNumericId(msgs, 1),
    thread_id: tid,
    role: "user",
    content: clean,
    tool_steps: [],
    cards: [],
    model: "",
    created_at: nowIso(),
  };
  const { reply, tool_steps, cards, quick_replies } = buildMetisReply(st, clean);
  const assistantMsg: MetisThreadMessage = {
    id: userMsg.id + 1,
    thread_id: tid,
    role: "assistant",
    content: reply,
    tool_steps,
    cards,
    quick_replies,
    model: "credenza-demo-metis",
    created_at: nowIso(),
    timings: {
      total_ms: 140,
      llm_ms: 85,
      tools_ms: 55,
      llm_calls: 1,
      tools_count: tool_steps.length,
      tools_offered: 4,
      speed_mode: "fast",
      streamed: true,
    },
  };
  st.messages[tid] = [...msgs, userMsg, assistantMsg];
  th.message_count = st.messages[tid].length;
  th.updated_at = nowIso();
  saveMetisState(st);

  return {
    reply,
    quick_replies,
    model: assistantMsg.model,
    thread_id: tid,
    thread: th,
    message: assistantMsg,
    tool_steps,
    cards,
    ui_commands: [],
    pending_actions: st.pending_actions,
    active_game: st.active_game,
    timings: assistantMsg.timings,
  };
}

export async function handleDemoMetisStream(
  payload: {
    message: string;
    thread_id?: number | null;
    channel?: string;
    active_context?: Record<string, unknown>;
    screen_image_b64?: string | null;
    nudge_id?: number | null;
    speed_mode?: MetisSpeedMode;
  },
  onEvent: (ev: MetisStreamEvent) => void
): Promise<MetisChatResponse> {
  const st = getMetisState();
  const res = appendChatTurn(st, payload);

  onEvent({ event: "status", data: { text: "Checking suite context..." } });
  await new Promise((r) => window.setTimeout(r, 60));

  for (const step of res.tool_steps) {
    onEvent({ event: "tool_done", data: step });
    await new Promise((r) => window.setTimeout(r, 45));
  }

  const words = res.reply.split(/(\s+)/);
  for (let i = 0; i < words.length; i += 4) {
    const chunk = words.slice(i, i + 4).join("");
    onEvent({ event: "delta", data: { text: chunk } });
    await new Promise((r) => window.setTimeout(r, 12));
  }

  onEvent({ event: "done", data: res });
  return res;
}

export function handleMetisDemoRequest(req: DemoParsedRequest): unknown | undefined {
  const { path, method, query, body } = req;
  if (!path.startsWith("/api/metis/") && path !== "/api/live/save-transcript") {
    return undefined;
  }
  const st = getMetisState();

  if (path === "/api/metis/state") {
    const res: MetisStateResponse = {
      config: st.config,
      ambient_mood: st.config.ambient_mood || "calm",
      in_quiet_hours: false,
      timer: st.timer,
      desk_pad: st.desk_pad,
      pending_actions: st.pending_actions,
      pending_count: st.pending_actions.filter((a) => a.status === "pending").length,
      nudges: st.nudges.filter((n) => !n.dismissed),
      unread_nudge_count: st.nudges.filter((n) => !n.dismissed && !n.read).length,
      memories: st.memories,
      tasks: st.tasks,
      task_summary: buildTaskSummary(st.tasks),
      open_task_count: st.tasks.filter((t) => t.status === "open").length,
      phrases: st.phrases,
      active_game: st.active_game,
      cmd_seq: 1,
      commands: [],
    };
    return res;
  }

  if (path === "/api/metis/config") {
    if (method === "PUT") {
      st.config = { ...st.config, ...(body as Partial<MetisConfig>) };
      saveMetisState(st);
    }
    return st.config;
  }

  if (path === "/api/metis/chat" && method === "POST") {
    return appendChatTurn(st, body as { message: string; thread_id?: number | null });
  }

  if (path === "/api/metis/capture" && method === "POST") {
    const p = body as { target: "memory" | "stock_notes"; content: string; title?: string; category?: string; symbol?: string };
    const mem: MetisMemory = {
      id: nextNumericId(st.memories, 1),
      category: p.category || "note",
      title: p.title || (p.symbol ? `${p.symbol} Note` : "Captured Note"),
      content: p.content,
      importance: 7,
      pinned: false,
      source: "capture",
      created_at: nowIso(),
      updated_at: nowIso(),
    };
    st.memories.unshift(mem);
    saveMetisState(st);
    return { ok: true, target: p.target, memory: mem, symbol: p.symbol, notes: p.content };
  }

  if (path === "/api/metis/threads") {
    return { threads: st.threads };
  }

  const thMatch = path.match(/^\/api\/metis\/threads\/(\d+)$/);
  if (thMatch) {
    const tid = Number(thMatch[1]);
    if (method === "DELETE") {
      st.threads = st.threads.filter((t) => t.id !== tid);
      delete st.messages[tid];
      saveMetisState(st);
      return { ok: true };
    }
    const thread = st.threads.find((t) => t.id === tid) ?? st.threads[0];
    return { thread, messages: st.messages[tid] || [] };
  }

  if (path === "/api/metis/memories" && method === "POST") {
    const p = body as { category: string; title: string; content: string; importance?: number; pinned?: boolean };
    const mem: MetisMemory = {
      id: nextNumericId(st.memories, 1),
      category: p.category || "note",
      title: p.title || "Untitled",
      content: p.content || "",
      importance: p.importance ?? 5,
      pinned: Boolean(p.pinned),
      source: "manual",
      created_at: nowIso(),
      updated_at: nowIso(),
    };
    st.memories.unshift(mem);
    saveMetisState(st);
    return mem;
  }

  const memMatch = path.match(/^\/api\/metis\/memories\/(\d+)$/);
  if (memMatch) {
    const mid = Number(memMatch[1]);
    if (method === "DELETE") {
      st.memories = st.memories.filter((m) => m.id !== mid);
      saveMetisState(st);
      return { ok: true };
    }
    const mem = st.memories.find((m) => m.id === mid);
    if (mem && method === "PUT") {
      Object.assign(mem, body as Partial<MetisMemory>, { updated_at: nowIso() });
      saveMetisState(st);
      return mem;
    }
  }

  if (path === "/api/metis/phrases") {
    if (method === "GET") {
      return { phrases: st.phrases };
    }
    if (method === "POST") {
      const p = body as { label: string; prompt: string; app_scope?: string; sort_order?: number };
      const phrase: MetisPhrase = {
        id: nextNumericId(st.phrases, 1),
        label: p.label,
        prompt: p.prompt,
        app_scope: p.app_scope || "all",
        sort_order: p.sort_order ?? 100,
        created_at: nowIso(),
        updated_at: nowIso(),
      };
      st.phrases.push(phrase);
      saveMetisState(st);
      return { phrase };
    }
  }

  const phraseMatch = path.match(/^\/api\/metis\/phrases\/(\d+)$/);
  if (phraseMatch) {
    const pid = Number(phraseMatch[1]);
    if (method === "DELETE") {
      st.phrases = st.phrases.filter((p) => p.id !== pid);
      saveMetisState(st);
      return { ok: true };
    }
    const phrase = st.phrases.find((p) => p.id === pid);
    if (phrase && method === "PUT") {
      Object.assign(phrase, body as Partial<MetisPhrase>, { updated_at: nowIso() });
      saveMetisState(st);
      return { phrase };
    }
  }

  const nudgeSnoozeMatch = path.match(/^\/api\/metis\/nudges\/(\d+)\/snooze$/);
  if (nudgeSnoozeMatch && method === "POST") {
    const nid = Number(nudgeSnoozeMatch[1]);
    const nudge = st.nudges.find((n) => n.id === nid);
    if (nudge) {
      nudge.dismissed = true;
      nudge.read = true;
      const task: MetisTask = {
        id: nextNumericId(st.tasks, 1),
        title: nudge.title,
        notes: nudge.body,
        status: "open",
        kind: "reminder",
        due_at: new Date(Date.now() + 3600_000).toISOString(),
        is_overdue: false,
        priority: 2,
        app_tag: "",
        recurrence: "",
        pinned_today: false,
        notified_at: null,
        completed_at: null,
        source: "nudge_snooze",
        created_at: nowIso(),
        updated_at: nowIso(),
      };
      st.tasks.unshift(task);
      saveMetisState(st);
      return { ok: true, nudge_id: nid, task };
    }
    return { ok: false };
  }

  if (path === "/api/metis/tasks") {
    if (method === "GET") {
      const status = query.get("status") || "all";
      const filtered = status === "all" ? st.tasks : st.tasks.filter((t) => t.status === status);
      return { tasks: filtered, summary: buildTaskSummary(st.tasks) };
    }
    if (method === "POST") {
      const p = body as {
        title: string;
        notes?: string;
        due_at?: string | null;
        priority?: number;
        app_tag?: string;
        recurrence?: string;
        pinned_today?: boolean;
        source?: string;
      };
      const task: MetisTask = {
        id: nextNumericId(st.tasks, 1),
        title: p.title,
        notes: p.notes || "",
        status: "open",
        kind: p.due_at ? "reminder" : "todo",
        due_at: p.due_at ?? null,
        is_overdue: false,
        priority: p.priority ?? 2,
        app_tag: p.app_tag || "",
        recurrence: p.recurrence || "",
        pinned_today: Boolean(p.pinned_today),
        notified_at: null,
        completed_at: null,
        source: p.source || "manual",
        created_at: nowIso(),
        updated_at: nowIso(),
      };
      st.tasks.unshift(task);
      saveMetisState(st);
      return { task };
    }
  }

  if (path === "/api/metis/tasks/bulk" && method === "POST") {
    const act = String((body as { action?: string })?.action || "").toLowerCase();
    let affected = 0;
    if (act === "clear_done") {
      const before = st.tasks.length;
      st.tasks = st.tasks.filter((t) => t.status !== "done");
      affected = before - st.tasks.length;
    } else if (act === "defer_overdue") {
      const tmrw = new Date(Date.now() + 24 * 3600_000).toISOString();
      for (const t of st.tasks) {
        if (t.status === "open" && t.is_overdue) {
          t.due_at = tmrw;
          t.is_overdue = false;
          t.updated_at = nowIso();
          affected++;
        }
      }
    }
    saveMetisState(st);
    return { action: act, affected, tasks: st.tasks };
  }

  const taskSnoozeMatch = path.match(/^\/api\/metis\/tasks\/(\d+)\/snooze$/);
  if (taskSnoozeMatch && method === "POST") {
    const tid = Number(taskSnoozeMatch[1]);
    const task = st.tasks.find((t) => t.id === tid);
    if (task) {
      task.due_at = new Date(Date.now() + 3600_000).toISOString();
      task.is_overdue = false;
      task.updated_at = nowIso();
      saveMetisState(st);
    }
    return { task };
  }

  const taskMatch = path.match(/^\/api\/metis\/tasks\/(\d+)$/);
  if (taskMatch) {
    const tid = Number(taskMatch[1]);
    if (method === "DELETE") {
      st.tasks = st.tasks.filter((t) => t.id !== tid);
      saveMetisState(st);
      return { ok: true };
    }
    const task = st.tasks.find((t) => t.id === tid);
    if (task && method === "PATCH") {
      const p = body as {
        title?: string;
        notes?: string;
        status?: string;
        due_at?: string | null;
        clear_due_at?: boolean;
        priority?: number;
        app_tag?: string;
        recurrence?: string;
        pinned_today?: boolean;
      };
      if (p.title !== undefined) task.title = p.title;
      if (p.notes !== undefined) task.notes = p.notes;
      if (p.priority !== undefined) task.priority = p.priority;
      if (p.app_tag !== undefined) task.app_tag = p.app_tag;
      if (p.recurrence !== undefined) task.recurrence = p.recurrence;
      if (p.pinned_today !== undefined) task.pinned_today = p.pinned_today;
      if (p.status !== undefined) {
        task.status = p.status;
        task.completed_at = p.status === "done" ? nowIso() : null;
        if (p.status === "done") task.pinned_today = false;
      }
      if (p.clear_due_at) task.due_at = null;
      else if (p.due_at !== undefined) task.due_at = p.due_at;
      task.updated_at = nowIso();
      saveMetisState(st);
      return { task };
    }
  }

  if (path === "/api/metis/desk-pad") {
    if (method === "POST") {
      const p = body as { action: string; content?: string };
      if (p.action === "clear") st.desk_pad.content = "";
      else if (p.action === "replace") st.desk_pad.content = p.content || "";
      else if (p.action === "append") st.desk_pad.content = [st.desk_pad.content, p.content].filter(Boolean).join("\n");
      else if (p.action === "prepend") st.desk_pad.content = [p.content, st.desk_pad.content].filter(Boolean).join("\n");
      st.desk_pad.version += 1;
      st.desk_pad.updated_at = nowIso();
      saveMetisState(st);
      return { ok: true, pad: st.desk_pad };
    }
    return st.desk_pad;
  }

  if (path === "/api/metis/desk-pad/notes" || path.startsWith("/api/metis/desk-pad/notes/")) {
    if (!Array.isArray(st.desk_pad_notes)) {
      const sample = "## Weekly Check-In\n- [ ] Review watchlist strikes\n- [x] Verify **Target Lock** weights";
      st.desk_pad_notes = [
        {
          id: 1,
          title: "Weekly Check-In",
          content: sample,
          char_count: sample.length,
          line_count: sample.split("\n").length,
          created_at: nowIso(),
          updated_at: nowIso(),
        },
      ];
      saveMetisState(st);
    }
    if (path.startsWith("/api/metis/desk-pad/notes/") && method === "DELETE") {
      const id = Number(path.split("/").pop());
      const before = st.desk_pad_notes.length;
      st.desk_pad_notes = st.desk_pad_notes.filter((n) => n.id !== id);
      saveMetisState(st);
      return { ok: before !== st.desk_pad_notes.length, deleted: before !== st.desk_pad_notes.length };
    }
    if (method === "POST") {
      const p = body as { title?: string; content?: string; note_id?: number | null; clear_pad?: boolean };
      const text = (p.content || "").trim() ? String(p.content) : st.desk_pad.content;
      const derived =
        (p.title || "").trim() ||
        text
          .split(/\r?\n/)
          .map((ln) => ln.trim().replace(/^(?:#{1,6}\s+|[-*•]\s+\[[ xX]\]\s+|[-*•]\s+|>\s+)/, "").trim())
          .find(Boolean) ||
        "Desk Pad Note";
      const now = nowIso();
      let note = p.note_id ? st.desk_pad_notes.find((n) => n.id === p.note_id) : undefined;
      if (note) {
        note.title = derived.slice(0, 120);
        note.content = text;
        note.char_count = text.length;
        note.line_count = text ? text.split("\n").length : 0;
        note.updated_at = now;
      } else {
        const nextId = st.desk_pad_notes.reduce((m, n) => Math.max(m, n.id), 0) + 1;
        note = {
          id: nextId,
          title: derived.slice(0, 120),
          content: text,
          char_count: text.length,
          line_count: text ? text.split("\n").length : 0,
          created_at: now,
          updated_at: now,
        };
        st.desk_pad_notes.unshift(note);
      }
      let clearedPad: MetisDeskPadState | null = null;
      if (p.clear_pad) {
        st.desk_pad.content = "";
        st.desk_pad.version += 1;
        st.desk_pad.updated_at = now;
        clearedPad = st.desk_pad;
      }
      saveMetisState(st);
      return { ok: true, note, pad: clearedPad };
    }
    const q = (req.query.get("q") || "").trim().toLowerCase();
    const list = q
      ? st.desk_pad_notes.filter(
          (n) => n.title.toLowerCase().includes(q) || n.content.toLowerCase().includes(q)
        )
      : st.desk_pad_notes;
    return { notes: list };
  }

  if (path === "/api/metis/timer") {
    if (method === "POST") {
      const p = body as { action: string; minutes?: number; seconds?: number; label?: string; muted?: boolean };
      const secs = (p.minutes ? p.minutes * 60 : 0) + (p.seconds || 0);
      if (p.action === "start") {
        const dur = secs > 0 ? secs : st.timer.duration_sec;
        st.timer.status = "running";
        st.timer.duration_sec = dur;
        st.timer.remaining_ms = dur * 1000;
        st.timer.ends_at_epoch_ms = Date.now() + dur * 1000;
      } else if (p.action === "pause") {
        st.timer.status = "paused";
        st.timer.ends_at_epoch_ms = null;
      } else if (p.action === "resume") {
        st.timer.status = "running";
        st.timer.ends_at_epoch_ms = Date.now() + st.timer.remaining_ms;
      } else if (p.action === "reset" || p.action === "stop") {
        st.timer.status = "idle";
        st.timer.remaining_ms = st.timer.duration_sec * 1000;
        st.timer.ends_at_epoch_ms = null;
      }
      if (p.label !== undefined) st.timer.label = p.label;
      if (p.muted !== undefined) st.timer.muted = p.muted;
      st.timer.remaining_formatted = formatTimerRemaining(st.timer.remaining_ms);
      st.timer.version += 1;
      st.timer.updated_at = nowIso();
      saveMetisState(st);
      return { ok: true, timer: st.timer };
    }
    return st.timer;
  }

  if (path === "/api/metis/nudges/read" && method === "POST") {
    for (const n of st.nudges) n.read = true;
    saveMetisState(st);
    return { ok: true, marked: st.nudges.length };
  }

  if (path === "/api/metis/nudges/dismiss" && method === "POST") {
    for (const n of st.nudges) n.dismissed = true;
    saveMetisState(st);
    return { ok: true, dismissed: st.nudges.length };
  }

  if (path === "/api/metis/briefing/run" && method === "POST") {
    return { created: 1, quiet_hours: false };
  }

  if (path === "/api/metis/nooner/latest" && method === "GET") {
    const today = new Date().toISOString().slice(0, 10);
    const demoEd = {
      id: 1,
      edition_date: today,
      is_weekend: [0, 6].includes(new Date().getDay()),
      title: `The Nooner · ${today}`,
      headline: "Midday tape steady; 2 fresh YouTube breakdowns & calm theaters.",
      summary_md: "**The Nooner**\nDemo midday broadcast ready.",
      spoken_script: "Good afternoon! Here is your demo Nooner broadcast.",
      chapters: [
        {
          id: "markets",
          title: "Midday Markets & Portfolio",
          accent: "emerald",
          kicker: "MARKETS",
          spoken_text: "Starting with markets, indices are holding steady at midday.",
          bullets: ["S&P 500 +0.42%, Nasdaq +0.68% into the lunch hour.", "Demo holdings remain above key support levels."],
          metrics: [{ label: "Regime", value: "Constructive", tone: "pos" }],
          links: [{ label: "Open Markets", href: "#/markets", external: false }],
          sources: ["Credenza Markets Tape", "Alpha Portfolio"],
        },
        {
          id: "youtube",
          title: "Morning YouTube Highlights",
          accent: "amber",
          kicker: "VIDEOS",
          spoken_text: "Two new videos are summarized from your morning feed.",
          bullets: ["Macro Check: Rate path commentary ahead of next CPI print.", "Tech Earnings Preview: Margins & capex guidance to watch."],
          metrics: [{ label: "Videos", value: "2", tone: "info" }],
          links: [{ label: "Alpha YouTube", href: "#/youtube", external: false }],
        },
        {
          id: "briefcase",
          title: "Briefcase Breaking Intel",
          accent: "rose",
          kicker: "INTEL",
          spoken_text: "Over on Briefcase, monitored theaters remain calm.",
          bullets: ["No confirmed escalations across priority corridors."],
          metrics: [{ label: "Watch Hits", value: "0", tone: "info" }],
          links: [{ label: "Open Briefcase", href: "#/sitroom/desk", external: false }],
        },
        {
          id: "desk",
          title: "Desk & Afternoon Radar",
          accent: "cyan",
          kicker: "DESK",
          spoken_text: "Your afternoon task slate is light. Have a great afternoon!",
          bullets: ["2 open tasks on your desk."],
          metrics: [{ label: "Open Tasks", value: "2", tone: "info" }],
          links: [{ label: "Companion Dock", href: "#/companion", external: false }],
        },
      ],
      sources: { youtube_count: 2, watch_count: 0, headline_count: 3, task_open_count: 2 },
      model_used: "demo",
      audio_duration_sec: 120,
      audio_engine: "kokoro",
      has_audio: false,
      has_ogg: false,
      telegram_text_sent: false,
      telegram_voice_sent: false,
      played_at: null,
      created_at: nowIso(),
      updated_at: nowIso(),
    };
    return {
      edition: demoEd,
      today_date: today,
      has_today: true,
      ready_unplayed: true,
      recent: [{ edition_date: today, is_weekend: demoEd.is_weekend, title: demoEd.title, headline: demoEd.headline, audio_duration_sec: 120, played_at: null, created_at: demoEd.created_at }],
    };
  }

  if (path === "/api/metis/nooner/generate" && method === "POST") {
    const latest = handleMetisDemoRequest({ path: "/api/metis/nooner/latest", method: "GET", body: null, query: new URLSearchParams() } as DemoParsedRequest);
    return latest;
  }

  if (path.startsWith("/api/metis/nooner/") && path.endsWith("/played") && method === "POST") {
    const latest = handleMetisDemoRequest({ path: "/api/metis/nooner/latest", method: "GET", body: null, query: new URLSearchParams() } as DemoParsedRequest) as Record<string, unknown>;
    return { ...latest, ready_unplayed: false };
  }

  if (path.startsWith("/api/metis/nooner/") && path.endsWith("/send-telegram") && method === "POST") {
    return { ok: true, text_sent: true, voice_sent: false, edition: null };
  }

  if (path === "/api/metis/listen/status" && method === "GET") {
    return { available: false, model: "small.en", device: "cpu", compute_type: "int8" };
  }

  if (path === "/api/metis/listen/transcribe" && method === "POST") {
    return { text: "Demo transcript chunk captured.", duration_ms: 120, model: "demo" };
  }

  if (path === "/api/metis/listen/pins" && method === "GET") {
    return { pins: [] };
  }

  if (path === "/api/metis/listen/pins" && method === "POST") {
    const p = (body || {}) as { title?: string; source_label?: string; transcript?: string; edition_date?: string };
    return {
      id: 1,
      edition_date: p.edition_date || new Date().toISOString().slice(0, 10),
      title: p.title || "Demo Live Capture",
      source_label: p.source_label || "Tab Audio",
      transcript: p.transcript || "",
      created_at: nowIso(),
    };
  }

  if (path.startsWith("/api/metis/listen/pins/") && method === "DELETE") {
    return { ok: true };
  }

  if (path === "/api/metis/arcade/action" && method === "POST") {
    const p = body as { action: string; mode?: string; topic?: string; user_input?: string };
    if (p.action === "end") {
      st.active_game = null;
      saveMetisState(st);
      return { status: "ended", message: "Arcade session ended.", game: null } as MetisArcadeResponse;
    }
    if (!st.active_game || p.action === "start") {
      st.active_game = {
        id: 1,
        mode: p.mode || "trivia_duel",
        topic: p.topic || "Markets & Tech",
        status: "active",
        score_user: 0,
        score_metis: 0,
        round_num: 1,
        prompt_text: "Which valuation metric measures price-to-earnings relative to projected multi-year EPS growth?",
        choices: ["PEG Ratio", "EV / Sales", "Current Ratio", "Dividend Payout"],
        last_feedback: "",
        hints_used: 0,
        updated_at: nowIso(),
      };
      saveMetisState(st);
      return { status: "active", message: "Started Demo Trivia round!", game: st.active_game } as MetisArcadeResponse;
    }
    const correct = (p.user_input || "").toLowerCase().includes("peg");
    if (correct) st.active_game.score_user += 1;
    else st.active_game.score_metis += 1;
    st.active_game.round_num += 1;
    st.active_game.last_feedback = correct ? "Spot on — PEG Ratio!" : "Close — the answer was PEG Ratio.";
    saveMetisState(st);
    return { status: "active", correct, message: st.active_game.last_feedback, game: st.active_game } as MetisArcadeResponse;
  }

  if (path.startsWith("/api/metis/gmail") || path.startsWith("/api/metis/telegram")) {
    return { ok: false, mode: "demo", gmail_address: "", sample_count: 0, auth_url: "#", redirect_uri: "", state: "", username: "", first_name: "", chat_id: "", chat_label: "", sent_chunks: 0 };
  }

  const fbMatch = path.match(/^\/api\/metis\/nudges\/(\d+)\/feedback$/);
  if (fbMatch && method === "POST") {
    const nid = Number(fbMatch[1]);
    const rating = Number((body as { rating?: number })?.rating ?? 1);
    const n = st.nudges.find((x) => x.id === nid);
    if (n) n.user_rating = rating;
    saveMetisState(st);
    return { ok: true, nudge_id: nid, category: n?.category || "spark_debate", rating, prefs: {} };
  }

  if (path === "/api/metis/sparks/prefs" && method === "GET") {
    return {
      prefs: {
        spark_debate: { flavor: "spark_debate", label: "Debate Spark", weight: 1.35, upvotes: 1, downvotes: 0 },
        spark_hidden_gem: { flavor: "spark_hidden_gem", label: "Hidden Gem", weight: 1.0, upvotes: 0, downvotes: 0 },
        spark_history: { flavor: "spark_history", label: "On This Day", weight: 1.0, upvotes: 0, downvotes: 0 },
        spark_riddle: { flavor: "spark_riddle", label: "Brain Teaser", weight: 1.0, upvotes: 0, downvotes: 0 },
        spark_curiosity: { flavor: "spark_curiosity", label: "Wildcard", weight: 1.0, upvotes: 0, downvotes: 0 },
      },
    };
  }

  if (path === "/api/metis/sparks/generate" && method === "POST") {
    const id = Date.now();
    const nudge = {
      id,
      dedup_key: `spark:demo:${id}`,
      category: "spark_debate",
      severity: "info",
      title: "Debate Curveball: Challenge Metis on AVGO (LONG)",
      body: "Metis holds AVGO LONG in her paper book. Steelman the opposite side and find the flaw.",
      action_hash: "#/metis?tab=debate&mode=stock&symbol=AVGO&foil=contrarian&topic=Challenge%20Metis%20on%20AVGO%20long%20conviction",
      read: false,
      spoken: false,
      dismissed: false,
      thread_id: null,
      delivered_channels: "ui",
      user_rating: null,
      created_at: nowIso(),
    };
    st.nudges = [nudge, ...st.nudges];
    saveMetisState(st);
    return { ok: true, nudge, prefs: {} };
  }

  if (path === "/api/metis/mnemosyne/huddle" && method === "GET") {
    return {
      date_et: "2027-01-01",
      greeting: "Good morning — here's your 60-second suite pulse.",
      latest_episode: null,
      latest_dream: null,
      due_decisions: [],
      recent_memos: [],
      open_tasks: {
        open_count: st.tasks.filter((t) => t.status === "open").length,
        overdue_count: 0,
        top_items: st.tasks.filter((t) => t.status === "open").slice(0, 3),
      },
      alpha_movers: [
        { symbol: "NVDA", price: 142.8, change_pct: 2.1 },
        { symbol: "MSFT", price: 438.4, change_pct: 1.2 },
        { symbol: "AVGO", price: 214.6, change_pct: -0.6 },
      ],
      buy_zone_count: 3,
      cross_suite: {},
      bullets: [
        {
          id: "b-macro",
          kind: "macro",
          label: "AI Diffusion 64.2 · AI Credit 56.4",
          detail: "Broadening enterprise adoption with selective private credit spreads (HY OAS 3.56%).",
          tone: "cyan",
          action_hash: "#/macro",
        },
        {
          id: "b-alpha",
          kind: "market",
          label: "3 Watchlist Names Near Buy Zone",
          detail: "NVDA (+2.1%), MSFT (+1.2%), and AVGO (-0.6%) leading active thesis setups.",
          tone: "emerald",
          action_hash: "#/portfolio",
        },
        {
          id: "b-briefcase",
          kind: "intel",
          label: "Briefcase Watch Calm",
          detail: "Zero high-severity multi-stream convergence anomalies across tracked theaters.",
          tone: "amber",
          action_hash: "#/sitroom/desk",
        },
        {
          id: "b-zettel",
          kind: "memory",
          label: "Zettelkasten · 2 Links Ready to Review",
          detail: "Connect your semiconductor cycle notes to recent hyperscaler CapEx memos.",
          tone: "violet",
          action_hash: "#/metis?tab=mnemosyne",
        },
      ],
      spoken_script: "Good morning. AI Diffusion sits at 64.2, AI Credit is selective at 56.4, three watchlist names are near your buy zone, and Briefcase reports calm skies.",
      summary_markdown: "**AI Diffusion:** 64.2 · **AI Credit:** 56.4 · **Buy Zone:** 3 names · **Briefcase:** Calm.",
    };
  }

  if (path === "/api/metis/mood/state" || path === "/api/metis/mood/set" || path === "/api/metis/mood/heartbeat") {
    const moodVal = ((body as { mood?: string })?.mood || "lively") as "quiet" | "calm" | "lively" | "on_duty";
    const drop = {
      id: 101,
      mood: moodVal,
      kind: "market_move",
      headline: "Macro Desk: AI Diffusion holds 64.2 as enterprise SaaS rev accelerates",
      spoken_text: "Quick note — AI Diffusion is holding at 64.2 with enterprise monetization catching up.",
      dedup_key: "demo:mood:101",
      action_hash: "#/macro",
      debate_hash: "#/metis?tab=debate&mode=topic&topic=Is%20enterprise%20AI%20monetization%20catching%20up%20to%20CapEx",
      chime_kind: "soft",
      speak_allowed: false,
      created_at: nowIso(),
    };
    return {
      mood: moodVal,
      catalog: [
        { id: "quiet", label: "Quiet", tagline: "Silent until invoked", accent: "#64748b", cooldown_minutes: 0, tts_speed_mult: 1.0, auto_speak: false },
        { id: "calm", label: "Calm", tagline: "Occasional reflections & quotes", accent: "#38bdf8", cooldown_minutes: 45, tts_speed_mult: 0.96, auto_speak: false },
        { id: "lively", label: "Lively", tagline: "Movers, uploads & news nudges", accent: "#d4a853", cooldown_minutes: 20, tts_speed_mult: 1.04, auto_speak: true },
        { id: "on_duty", label: "On Duty", tagline: "Focused alerts & briefs", accent: "#10b981", cooldown_minutes: 15, tts_speed_mult: 1.02, auto_speak: true },
      ],
      latest: drop,
      recent: [drop],
      dropped: false,
    };
  }

  if (path === "/api/metis/avatar/vrm/status") {
    return { available: false, has_vrm: false, url: null };
  }

  if (path === "/api/metis/desk-pad/notes" && method === "GET") {
    return {
      notes: [
        {
          id: 1,
          title: "Weekly Macro & Credit Checklist",
          content_md: "- Verify HY OAS vs. 4.0% threshold\n- Review BDC P/NAV dispersion\n- Check hyperscaler CapEx guidance",
          updated_at: nowIso(),
          created_at: nowIso(),
        },
        {
          id: 2,
          title: "Q1 Valuation Guardrails",
          content_md: "- Keep core sleeve drift inside ±3%\n- Require ≥20% margin of safety on cyclicals",
          updated_at: nowIso(),
          created_at: nowIso(),
        },
      ],
    };
  }
  if (path === "/api/metis/desk-pad/notes" && method === "POST") {
    const p = (body || {}) as { title?: string; content_md?: string };
    return { note: { id: Date.now(), title: p.title || "Untitled Note", content_md: p.content_md || "", updated_at: nowIso(), created_at: nowIso() } };
  }
  if (path.startsWith("/api/metis/desk-pad/notes/") && (method === "PUT" || method === "PATCH")) {
    const p = (body || {}) as { title?: string; content_md?: string };
    return { note: { id: Number(path.split("/").pop()) || 1, title: p.title || "Note", content_md: p.content_md || "", updated_at: nowIso(), created_at: nowIso() } };
  }
  if (path.startsWith("/api/metis/desk-pad/notes/") && method === "DELETE") {
    return { ok: true };
  }

  if (path === "/api/metis/zettel/graph" && method === "GET") {
    return { nodes: [], edges: [], stats: { note_count: 0, link_count: 0 } };
  }
  if (path === "/api/metis/mnemosyne/episodes") return { episodes: [] };
  if (path === "/api/metis/mnemosyne/decisions") return { decisions: [] };
  if (path === "/api/metis/mnemosyne/dreams") return { dreams: [] };
  if (path === "/api/metis/mnemosyne/handoffs") return { handoffs: [] };

  if (path === "/api/live/save-transcript") {
    return { thread_id: 1, message_id: 1 };
  }

  return undefined;
}
