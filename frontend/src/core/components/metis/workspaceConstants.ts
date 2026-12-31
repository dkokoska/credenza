export const NUDGE_CAT_LABELS: Record<string, string> = {
  morning_brief: "Morning Brief",
  nooner: "The Nooner",
  debate: "Debate Desk",
  day_wrap: "Day Wrap",
  holding_guard: "Holding Guard",
  prebuy: "Pre-Buy Zone",
  tactical_market: "2-5D Outlook",
  bargain_radar: "Bargain Radar",
  sitroom_watch: "Watch Alert",
  sitroom_flashpoint: "Confirmed Escalation",
  sitroom_odds_shock: "Odds Shock",
  sitroom_convergence: "Convergence",
  metis_portfolio: "Metis Portfolio",
  spark_debate: "Debate Spark",
  spark_hidden_gem: "Hidden Gem",
  spark_history: "On This Day",
  spark_riddle: "Brain Teaser",
  spark_curiosity: "Wildcard",
  sports_live: "Live Sports",
  timer: "Desk Timer",
  reminder: "Reminder",
};

export interface MetisStageTheme {
  isLight?: boolean;
  cardBg?: string;
  subCardBg?: string;
  inputBg?: string;
  borderCls?: string;
  dividerCls?: string;
  textPrimary?: string;
  textSecondary?: string;
  textMuted?: string;
  accentText?: string;
  accentBtn?: string;
  accentSoft?: string;
  userBubble?: string;
  aiBubble?: string;
  badgeCls?: string;
}

export type MetisTab = "chat" | "nooner" | "debate" | "tasks" | "arcade" | "memory" | "comms";

const IS_STANDALONE_ALPHA = import.meta.env.VITE_ALPHA_STANDALONE === "true";
const IS_STANDALONE_BRIEFCASE = import.meta.env.VITE_BRIEFCASE_STANDALONE === "true";

export const MEMORY_CATEGORIES = IS_STANDALONE_BRIEFCASE
  ? [
      { value: "analysis_rule", label: "Analysis Rule" },
      { value: "watch_focus", label: "Watch Focus" },
      { value: "source_note", label: "Source Note" },
      { value: "goal", label: "Goal" },
      { value: "preference", label: "Preference" },
      { value: "contact", label: "Contact" },
    ]
  : IS_STANDALONE_ALPHA
  ? [
      { value: "investing_rule", label: "Investing Rule" },
      { value: "retirement", label: "Retirement" },
      { value: "goal", label: "Goal" },
      { value: "preference", label: "Preference" },
      { value: "contact", label: "Contact" },
    ]
  : [
      { value: "investing_rule", label: "Investing Rule" },
      { value: "retirement", label: "Retirement" },
      { value: "goal", label: "Goal" },
      { value: "gaming", label: "Gaming" },
      { value: "preference", label: "Preference" },
      { value: "contact", label: "Contact" },
    ];

export function fmtTaskDue(dueAt: string | null | undefined): string {
  if (!dueAt) return "";
  try {
    const d = new Date(dueAt);
    if (Number.isNaN(d.getTime())) return String(dueAt);
    return d.toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
  } catch {
    return String(dueAt);
  }
}

export function fmtRelativeIso(iso: string | null | undefined): string {
  if (!iso) return "";
  const ms = Date.parse(iso);
  if (Number.isNaN(ms)) return "";
  const mins = Math.max(0, Math.floor((Date.now() - ms) / 60000));
  if (mins < 1) return "Just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}
