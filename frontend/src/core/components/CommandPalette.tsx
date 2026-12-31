import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  BellPlus,
  Bookmark,
  Bot,
  Compass,
  DatabaseBackup,
  Film,
  Loader2,
  Lock,
  MessageSquare,
  Search,
  Sparkles,
  Target,
  Timer,
  TrendingUp,
  X,
} from "lucide-react";
import { coreApi } from "../api";
import { OPTIONAL_APP_PLUGINS } from "../plugins";
import type { AppManifest, OmnisearchResultItem } from "../types";

interface PaletteItem {
  id: string;
  group: string;
  title: string;
  subtitle: string;
  badge?: string;
  icon: React.ReactNode;
  run: () => void | Promise<void>;
}

interface CommandPaletteProps {
  apps: AppManifest[];
  alphaLocked: boolean;
  onNavigateHash: (hash: string) => void;
  onOpenClipInbox: () => void;
}

export const CommandPalette: React.FC<CommandPaletteProps> = ({
  apps,
  alphaLocked,
  onNavigateHash,
  onOpenClipInbox,
}) => {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [activeIdx, setActiveIdx] = useState(0);
  const [entityResults, setEntityResults] = useState<OmnisearchResultItem[]>([]);
  const [searching, setSearching] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k" && !e.shiftKey && !e.altKey) {
        e.preventDefault();
        setOpen((v) => {
          const next = !v;
          if (next) {
            setQuery("");
            setActiveIdx(0);
            setFeedback(null);
          }
          return next;
        });
      }
    };
    const onOpenEvent = () => {
      setQuery("");
      setActiveIdx(0);
      setFeedback(null);
      setOpen(true);
    };
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("credenza:open-command-palette", onOpenEvent);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("credenza:open-command-palette", onOpenEvent);
    };
  }, []);

  useEffect(() => {
    if (open) {
      const id = window.setTimeout(() => inputRef.current?.focus(), 20);
      return () => window.clearTimeout(id);
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const raw = query.trim();
    if (raw.startsWith(">")) {
      setEntityResults([]);
      setSearching(false);
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(() => {
      setSearching(true);
      coreApi
        .omnisearch(raw, 20)
        .then((res) => {
          if (!cancelled) setEntityResults(res.results || []);
        })
        .catch(() => {
          if (!cancelled) setEntityResults([]);
        })
        .finally(() => {
          if (!cancelled) setSearching(false);
        });
    }, raw ? 140 : 0);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [open, query]);

  const items = useMemo<PaletteItem[]>(() => {
    const raw = query.trim();
    const isActionMode = raw.startsWith(">");
    const q = (isActionMode ? raw.slice(1) : raw).trim();
    const qLow = q.toLowerCase();
    const out: PaletteItem[] = [];

    const closeSoon = (msg?: string) => {
      if (msg) {
        setFeedback(msg);
        window.setTimeout(() => {
          setOpen(false);
          setFeedback(null);
        }, 700);
      } else {
        setOpen(false);
      }
    };

    // Quick actions (always prioritized in `>` mode or matching query)
    const quickActions: PaletteItem[] = [];
    if (q) {
      quickActions.push({
        id: "qa:ask-metis",
        group: "Quick Actions",
        title: `Ask Metis: "${q}"`,
        subtitle: "Open Metis drawer with this prompt",
        badge: "AI",
        icon: <Sparkles className="w-4 h-4 text-violet-300" />,
        run: () => {
          setOpen(false);
          window.dispatchEvent(new CustomEvent("credenza:ask-metis", { detail: { prompt: q } }));
        },
      });
      quickActions.push({
        id: "qa:add-reminder",
        group: "Quick Actions",
        title: `Add Reminder: "${q}"`,
        subtitle: "Save directly to Metis Tasks",
        badge: "Task",
        icon: <BellPlus className="w-4 h-4 text-emerald-300" />,
        run: async () => {
          const res = await coreApi.runQuickAction("add_reminder", { title: q });
          closeSoon(res.message);
        },
      });
      quickActions.push({
        id: "qa:clip-note",
        group: "Quick Actions",
        title: q.startsWith("http") ? `Clip URL: ${q}` : `Save Note to Clip Stash`,
        subtitle: "Stash locally with auto-routing",
        badge: "Clip",
        icon: <Bookmark className="w-4 h-4 text-amber-300" />,
        run: async () => {
          const isUrl = /^https?:\/\//i.test(q);
          await coreApi.createClip(isUrl ? { url: q } : { note: q });
          closeSoon("Saved to Clip Stash.");
        },
      });
    }

    const staticActions: PaletteItem[] = [
      {
        id: "qa:timer-15",
        group: "Quick Actions",
        title: "Start 15-Minute Desk Timer",
        subtitle: "Synced across Main & Companion Dock",
        badge: "Timer",
        icon: <Timer className="w-4 h-4 text-cyan-300" />,
        run: async () => {
          const res = await coreApi.runQuickAction("start_timer", { minutes: 15, label: "Focus Timer" });
          closeSoon(res.message);
        },
      },
      {
        id: "qa:open-clips",
        group: "Quick Actions",
        title: "Open Clip Stash Inbox",
        subtitle: "View, search & route saved links and notes",
        badge: "Stash",
        icon: <Bookmark className="w-4 h-4 text-amber-300" />,
        run: () => {
          setOpen(false);
          onOpenClipInbox();
        },
      },
      {
        id: "qa:open-metis-studio",
        group: "Quick Actions",
        title: "Open Metis Studio",
        subtitle: "Full-page Chat, Debate Desk, The Nooner & Memory",
        badge: "Metis",
        icon: <MessageSquare className="w-4 h-4 text-violet-300" />,
        run: () => {
          setOpen(false);
          onNavigateHash("#/metis");
        },
      },
      {
        id: "qa:open-metis-debate",
        group: "Quick Actions",
        title: "Open Metis Debate Desk",
        subtitle: "Two-voice Bull/Bear, Flashpoint & Open debates",
        badge: "Debate",
        icon: <Compass className="w-4 h-4 text-rose-300" />,
        run: () => {
          setOpen(false);
          onNavigateHash("#/metis?tab=debate");
        },
      },
      {
        id: "qa:open-metis",
        group: "Quick Actions",
        title: "Open Metis Quick-Bar",
        subtitle: "Ask a suite-wide question or start voice",
        badge: "Metis",
        icon: <MessageSquare className="w-4 h-4 text-violet-300" />,
        run: () => {
          setOpen(false);
          window.dispatchEvent(new CustomEvent("metis:open-quickbar"));
        },
      },
      {
        id: "qa:dinner-wheel",
        group: "Quick Actions",
        title: "Open What's For Dinner Studio",
        subtitle: "Jump to Chef dinner ideas & spinner",
        badge: "Chef",
        icon: <Compass className="w-4 h-4 text-emerald-300" />,
        run: () => {
          setOpen(false);
          onNavigateHash("#/chef/tonight");
        },
      },
      {
        id: "qa:run-backup",
        group: "Quick Actions",
        title: "Run SQLite Backup Now",
        subtitle: "Online snapshot + gzip + integrity check",
        badge: "Vault",
        icon: <DatabaseBackup className="w-4 h-4 text-sky-300" />,
        run: async () => {
          setFeedback("Running online backup...");
          const res = await coreApi.runQuickAction("run_backup", { include_catalogs: false });
          closeSoon(res.message);
        },
      },
    ];

    const enabledIds = new Set(apps.map((a) => a.id));

    if (enabledIds.has("reel")) {
      staticActions.push({
        id: "qa:open-reel-inbox",
        group: "Quick Actions",
        title: "Open Reel Inbox",
        subtitle: "Jump to saved clips & video inbox in Reel",
        badge: "Reel",
        icon: <Film className="w-4 h-4 text-sky-300" />,
        run: () => {
          setOpen(false);
          onNavigateHash("#/reel/inbox");
        },
      });
    }

    for (const plugin of OPTIONAL_APP_PLUGINS) {
      if (!enabledIds.has(plugin.id) || !plugin.quickActions?.length) continue;
      for (const qa of plugin.quickActions) {
        staticActions.push({
          id: qa.id,
          group: "Quick Actions",
          title: qa.title,
          subtitle: qa.subtitle,
          badge: qa.badge,
          icon: qa.icon ?? <Compass className="w-4 h-4 text-amber-300" />,
          run: () => {
            setOpen(false);
            onNavigateHash(qa.hash);
          },
        });
      }
    }

    if (!alphaLocked && enabledIds.has("stocks")) {
      staticActions.unshift(
        {
          id: "qa:open-quant-workbench",
          group: "Quick Actions",
          title: "Open Alpha Quant Workbench",
          subtitle: "Tool-grounded quant analysis & portfolio audit",
          badge: "Quant",
          icon: <Bot className="w-4 h-4 text-cyan-300" />,
          run: () => {
            setOpen(false);
            onNavigateHash("#/stocks/agent");
          },
        },
        {
          id: "qa:open-target-lock",
          group: "Quick Actions",
          title: "Open Target Lock (PT Builder)",
          subtitle: "Compare model price targets vs Street consensus",
          badge: "Target Lock",
          icon: <Target className="w-4 h-4 text-emerald-300" />,
          run: () => {
            setOpen(false);
            onNavigateHash("#/pt-builder");
          },
        },
        {
          id: "qa:quick-prices",
          group: "Quick Actions",
          title: "Refresh Alpha Quick Prices",
          subtitle: "Trigger stocks_ticker_pulse immediately",
          badge: "Alpha",
          icon: <TrendingUp className="w-4 h-4 text-cyan-300" />,
          run: async () => {
            setFeedback("Refreshing prices...");
            const res = await coreApi.runQuickAction("quick_prices");
            closeSoon(res.message);
          },
        }
      );
    }

    const filteredStatic = isActionMode || !qLow
      ? staticActions.filter(
          (a) => !qLow || a.title.toLowerCase().includes(qLow) || a.subtitle.toLowerCase().includes(qLow)
        )
      : staticActions.filter((a) => a.title.toLowerCase().includes(qLow));

    if (isActionMode) {
      out.push(...quickActions, ...filteredStatic);
      return out;
    }

    // Entity search hits from backend
    for (const r of entityResults) {
      out.push({
        id: `ent:${r.id}`,
        group: r.kind === "stock" ? "Stocks" : r.kind === "recipe" ? "Chef" : r.kind === "person" || r.kind === "album" ? "Darkroom" : r.kind === "clip" ? "Recent Clips" : r.kind === "task" ? "Reminders" : "Results",
        title: r.title,
        subtitle: r.subtitle,
        badge: r.badge,
        icon:
          r.kind === "stock" ? (
            <TrendingUp className="w-4 h-4 text-cyan-400" />
          ) : r.kind === "clip" ? (
            <Bookmark className="w-4 h-4 text-amber-400" />
          ) : r.kind === "task" ? (
            <BellPlus className="w-4 h-4 text-emerald-400" />
          ) : (
            <Search className="w-4 h-4 text-slate-400" />
          ),
        run: () => {
          setOpen(false);
          if (r.action === "open_clip") {
            onOpenClipInbox();
          } else if (r.action === "open_tasks") {
            window.dispatchEvent(new CustomEvent("metis:open-drawer", { detail: { tab: "tasks" } }));
          } else if (r.hash) {
            onNavigateHash(r.hash);
          }
        },
      });
    }

    // Navigation views matching query
    if (qLow) {
      const navMatches: PaletteItem[] = [];
      for (const app of apps) {
        if (app.name.toLowerCase().includes(qLow) || app.subtitle.toLowerCase().includes(qLow)) {
          navMatches.push({
            id: `app:${app.id}`,
            group: "Navigate",
            title: app.name,
            subtitle: app.subtitle,
            badge: "App",
            icon: <span className="text-slate-300">{app.icon}</span>,
            run: () => {
              setOpen(false);
              onNavigateHash(app.defaultHash);
            },
          });
        }
        for (const item of app.navItems) {
          if (item.label.toLowerCase().includes(qLow)) {
            navMatches.push({
              id: `nav:${app.id}:${item.id}`,
              group: "Navigate",
              title: `${app.name} → ${item.label}`,
              subtitle: item.hash,
              badge: "View",
              icon: <span className="text-slate-400">{item.icon}</span>,
              run: () => {
                setOpen(false);
                onNavigateHash(item.hash);
              },
            });
          }
        }
      }
      out.push(...navMatches.slice(0, 6));
      out.push(...filteredStatic.slice(0, 3), ...quickActions);
    } else {
      out.push(...staticActions.slice(0, 5));
    }

    return out;
  }, [query, entityResults, apps, alphaLocked, onNavigateHash, onOpenClipInbox]);

  useEffect(() => {
    setActiveIdx(0);
  }, [query, items.length]);

  if (!open) return null;

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") {
      e.preventDefault();
      setOpen(false);
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      setActiveIdx((i) => Math.min(Math.max(0, items.length - 1), i + 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActiveIdx((i) => Math.max(0, i - 1));
    } else if (e.key === "Enter" && items[activeIdx]) {
      e.preventDefault();
      void Promise.resolve(items[activeIdx].run()).catch((err) => {
        setFeedback(err instanceof Error ? err.message : "Action failed.");
      });
    }
  };

  let lastGroup = "";

  return (
    <div
      className="fixed inset-0 z-[70] flex items-start justify-center bg-black/70 backdrop-blur-sm px-3 pt-[8vh] sm:pt-[12vh]"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) setOpen(false);
      }}
    >
      <div
        role="dialog"
        aria-label="Credenza Command Palette"
        className="w-full max-w-2xl rounded-2xl border border-slate-700/90 bg-[#0b1120] shadow-2xl overflow-hidden flex flex-col max-h-[75vh]"
      >
        <div className="flex items-center gap-2.5 px-4 py-3 border-b border-slate-800">
          {searching ? (
            <Loader2 className="w-4 h-4 text-cyan-400 animate-spin shrink-0" />
          ) : (
            <Search className="w-4 h-4 text-cyan-400 shrink-0" />
          )}
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Search stocks, recipes, photos, games, dossiers… or type > for actions"
            className="flex-1 min-w-0 bg-transparent text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none"
          />
          {alphaLocked && (
            <span
              className="hidden sm:inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-amber-500/10 border border-amber-500/30 text-[10px] font-semibold text-amber-300 shrink-0"
              title="Alpha is locked — portfolio & antechamber tags are hidden"
            >
              <Lock className="w-2.5 h-2.5" />
              Alpha locked
            </span>
          )}
          <button
            type="button"
            onClick={() => setOpen(false)}
            className="p-1 rounded-md text-slate-400 hover:text-slate-100 hover:bg-slate-800"
            aria-label="Close command palette"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {feedback && (
          <div className="px-4 py-2 bg-emerald-500/15 border-b border-emerald-500/30 text-xs text-emerald-200 font-medium">
            {feedback}
          </div>
        )}

        <div className="flex-1 overflow-y-auto p-2 space-y-0.5">
          {items.length === 0 ? (
            <div className="py-10 text-center text-xs text-slate-500">
              No matching entries. Try another keyword or press <span className="font-mono text-slate-300">&gt;</span> for quick actions.
            </div>
          ) : (
            items.map((item, idx) => {
              const showGroup = item.group !== lastGroup;
              lastGroup = item.group;
              const selected = idx === activeIdx;
              return (
                <React.Fragment key={item.id}>
                  {showGroup && (
                    <div className="px-2.5 pt-2 pb-1 text-[10px] font-bold uppercase tracking-wider text-slate-500">
                      {item.group}
                    </div>
                  )}
                  <button
                    type="button"
                    onMouseEnter={() => setActiveIdx(idx)}
                    onClick={() => {
                      void Promise.resolve(item.run()).catch((err) => {
                        setFeedback(err instanceof Error ? err.message : "Action failed.");
                      });
                    }}
                    className={`w-full flex items-center gap-3 px-3 py-2 rounded-lg text-left transition ${
                      selected
                        ? "bg-cyan-500/15 border border-cyan-500/35 text-slate-100"
                        : "border border-transparent text-slate-300 hover:bg-slate-800/60"
                    }`}
                  >
                    <span className="shrink-0">{item.icon}</span>
                    <div className="flex-1 min-w-0">
                      <div className="text-xs font-semibold truncate">{item.title}</div>
                      {item.subtitle && (
                        <div className="text-[11px] text-slate-400 truncate">{item.subtitle}</div>
                      )}
                    </div>
                    {item.badge && (
                      <span className="shrink-0 px-2 py-0.5 rounded-md bg-slate-800 border border-slate-700 text-[10px] font-semibold text-slate-300">
                        {item.badge}
                      </span>
                    )}
                  </button>
                </React.Fragment>
              );
            })
          )}
        </div>

        <div className="px-4 py-2 border-t border-slate-800 bg-slate-950/60 flex items-center justify-between text-[10px] text-slate-500">
          <div className="flex items-center gap-3">
            <span>
              <kbd className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 font-mono">↑↓</kbd> navigate
            </span>
            <span>
              <kbd className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 font-mono">↵</kbd> run
            </span>
            <span>
              <kbd className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 font-mono">&gt;</kbd> actions
            </span>
          </div>
          <span>
            <kbd className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 font-mono">Ctrl+K</kbd>
          </span>
        </div>
      </div>
    </div>
  );
};
