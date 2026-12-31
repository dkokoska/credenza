import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  ArrowUpRight,
  Bell,
  Bookmark,
  BookOpen,
  Camera,
  Check,
  ChefHat,
  ChevronDown,
  Clock,
  Cloud,
  Command,
  Cpu,
  Crosshair,
  EyeOff,
  Film,
  Gamepad2,
  Headphones,
  ListTodo,
  Loader2,
  Lock,
  Pause,
  Plane,
  Play,
  Plus,
  RefreshCw,
  Send,
  ShieldAlert,
  Sparkles,
  Star,
  ThumbsDown,
  ThumbsUp,
  Trophy,
  Tv,
  Utensils,
  Volume2,
  Wrench,
  X,
} from "lucide-react";
import { coreApi } from "../api";
import { CredenzaLogo } from "../components/CredenzaLogo";
import { GreatReadReaderModal } from "../components/GreatReadReaderModal";
import { openQuickTodoSheet } from "../components/QuickTodoSheet";
import { metisApi } from "../metis/api";
import { OPTIONAL_APP_PLUGINS } from "../plugins";
import type {
  AppManifest,
  DailyBriefingEditorialNote,
  DailyBriefingGreatReads,
  DailyBriefingResponse,
  DeskWeatherResponse,
  GreatReadArticle,
} from "../types";

interface Props {
  enabledApps?: AppManifest[];
  onNavigateHash: (hash: string) => void;
  onExit?: () => void;
}

function fmtMoney(v?: number | null, digits = 0): string {
  if (v == null || Number.isNaN(v)) return "—";
  return `$${Number(v).toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}`;
}

function fmtPct(v?: number | null): string {
  if (v == null || Number.isNaN(v)) return "";
  const pct = Math.abs(v) <= 1 ? v * 100 : v;
  return `${pct >= 0 ? "+" : ""}${pct.toFixed(2)}%`;
}

function fmtPrice(v?: number | null): string {
  if (v == null || Number.isNaN(v)) return "—";
  return Number(v).toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function fmtAudioTime(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return "0:00";
  const total = Math.floor(sec);
  const mins = Math.floor(total / 60);
  const rem = total % 60;
  return `${mins}:${rem < 10 ? "0" : ""}${rem}`;
}

function fmtEditorialTimestamp(iso?: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

type AudioVoiceChoice = "Charon" | "Kore" | "Browser";

function buildDeterministicLead(data: DailyBriefingResponse | null): {
  kicker: string;
  headline: string;
  deck: string;
  paragraphs: string[];
  bullets: string[];
} {
  if (!data) {
    return {
      kicker: "Morning Edition",
      headline: "The Credenza Chronicle Dispatch",
      deck: "Cross-suite command overview across intelligence, kitchen, vault, and markets.",
      paragraphs: [],
      bullets: [],
    };
  }

  const alpha = data.alpha;
  const bc = data.briefcase;
  const chef = data.chef;
  const wr = data.watchroom;
  const bullets: string[] = [];

  let headline = `${data.meta.greeting || "Today"} · Suite Command Dispatch`;
  if (bc?.global_brief?.headline) {
    headline = bc.global_brief.headline;
  } else if (!alpha?.locked && alpha?.enabled && alpha.portfolio && alpha.portfolio.holding_count > 0) {
    const dir = (alpha.portfolio.day_pnl ?? 0) >= 0 ? "Advances" : "Eases";
    headline = `Portfolio ${dir} Amid ${alpha.regime || "Measured"} Market Tape`;
  } else if ((chef?.expiring_soon_count ?? 0) > 0) {
    headline = `Kitchen Priority: ${chef.expiring_soon_count} Pantry Item${chef.expiring_soon_count === 1 ? "" : "s"} Expiring Within 72 Hours`;
  } else {
    for (const plugin of OPTIONAL_APP_PLUGINS) {
      const altHeadline = plugin.getBriefingFallbackHeadline?.(data, fmtMoney);
      if (altHeadline) {
        headline = altHeadline;
        break;
      }
    }
  }

  const deckParts: string[] = [];
  if (alpha?.locked) {
    deckParts.push("Alpha portfolio private until unlocked");
  } else if (alpha?.enabled) {
    deckParts.push(`Regime: ${alpha.regime || "Cached"}`);
  }
  if (bc?.enabled && bc.theater_deltas.length > 0) {
    const top = bc.theater_deltas[0];
    deckParts.push(`${top.theater.replace(/_/g, " ")} ${top.escalation_score}/100`);
  }
  if (chef?.enabled && chef.today_meals.length > 0) {
    deckParts.push(`Tonight: ${chef.today_meals[0].title}`);
  } else if (chef?.enabled && (chef.hopper_active?.length ?? 0) > 0) {
    deckParts.push(`Hopper: ${chef.hopper_count ?? chef.hopper_active!.length} dinners ready`);
  }
  const deck =
    deckParts.join(" · ") ||
    "Live cross-room synthesis from your local SQLite vaults, feeds, and background harvesters.";

  const paragraphs: string[] = [];
  if (bc?.global_brief?.summary) {
    paragraphs.push(bc.global_brief.summary);
  } else if (bc?.domestic_headline) {
    paragraphs.push(`Homeland Monitor: ${bc.domestic_headline}`);
  }

  const p2Bits: string[] = [];
  if (!alpha?.locked && alpha?.enabled && alpha.portfolio) {
    const pnl = alpha.portfolio.day_pnl ?? 0;
    p2Bits.push(
      `Alpha tracks ${alpha.portfolio.holding_count} positions totaling ${fmtMoney(alpha.portfolio.total_value)} ` +
        `(Day ${pnl >= 0 ? "+" : ""}${fmtMoney(pnl)}, Cash ${fmtMoney(alpha.portfolio.cash)}).`
    );
  }
  if (chef?.enabled) {
    if (chef.today_meals.length > 0) {
      p2Bits.push(`Tonight's table features ${chef.today_meals.map((m) => m.title).join(", ")}.`);
    } else if (chef.hopper_active && chef.hopper_active.length > 0) {
      p2Bits.push(
        `Dinner Hopper holds ${chef.hopper_count ?? chef.hopper_active.length} options including ${chef.hopper_active
          .slice(0, 2)
          .map((h) => h.title)
          .join(" and ")}.`
      );
    } else if (chef.expiring_pantry.length > 0) {
      p2Bits.push(
        `No dinner is scheduled yet, while ${chef.expiring_pantry.length} fridge/pantry items expire soon.`
      );
    }
  }
  for (const plugin of OPTIONAL_APP_PLUGINS) {
    const bit = plugin.getBriefingNarrativeBit?.(data, fmtMoney);
    if (bit) {
      p2Bits.push(bit);
    }
  }
  if (p2Bits.length > 0) {
    paragraphs.push(p2Bits.join(" "));
  }

  if (!alpha?.locked && (alpha?.prebuy?.in_buy_zone_count ?? 0) > 0) {
    bullets.push(
      `Antechamber Strike Zone: ${alpha.prebuy!.in_buy_zone.map((p) => p.symbol).join(", ")} in target entry range.`
    );
  }
  if (bc?.theater_deltas && bc.theater_deltas.length > 0) {
    const top = bc.theater_deltas[0];
    bullets.push(
      `Briefcase Top Theater: ${top.theater.replace(/_/g, " ")} at ${top.escalation_score}/100 (${
        top.delta >= 0 ? `+${top.delta}` : top.delta
      }).`
    );
  }
  if ((chef?.expiring_soon_count ?? 0) > 0) {
    bullets.push(
      `Use Soon (${chef.expiring_soon_count}): ${chef.expiring_pantry
        .slice(0, 3)
        .map((it) => it.name)
        .join(", ")}.`
    );
  }
  if ((wr?.live_games?.length ?? 0) > 0) {
    bullets.push(`Live Now: ${wr.live_games.map((g) => `${g.name} (${g.status_detail})`).join(" · ")}.`);
  }

  return {
    kicker: bc?.global_brief?.alert_level ? `Morning Desk · ${bc.global_brief.alert_level}` : "The Morning Desk",
    headline,
    deck,
    paragraphs,
    bullets,
  };
}

const FRONT_PAGE_CACHE_KEY = "credenza_front_page_cache_v2";
const FRONT_PAGE_WEATHER_CACHE_KEY = "credenza_front_page_weather_v1";
const GREAT_READ_TOPICS = ["All", "Saved", "Science", "Tech", "Ideas", "History & Art", "Curiosities"] as const;
type GreatReadTopic = (typeof GREAT_READ_TOPICS)[number];

function getEditionLabel(): string {
  const hr = new Date().getHours();
  if (hr < 12) return "Morning Edition";
  if (hr < 17) return "Afternoon Edition";
  return "Evening Edition";
}

function loadCachedFrontPage(): DailyBriefingResponse | null {
  try {
    const raw = localStorage.getItem(FRONT_PAGE_CACHE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as DailyBriefingResponse;
    return parsed && typeof parsed === "object" && parsed.meta ? parsed : null;
  } catch {
    return null;
  }
}

function loadCachedWeather(): DeskWeatherResponse | null {
  try {
    const raw = localStorage.getItem(FRONT_PAGE_WEATHER_CACHE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as DeskWeatherResponse;
    return parsed && typeof parsed === "object" && typeof parsed.temp_f === "number" ? parsed : null;
  } catch {
    return null;
  }
}

export const DailyBriefingPage: React.FC<Props> = ({ onNavigateHash }) => {
  const [data, setData] = useState<DailyBriefingResponse | null>(() => loadCachedFrontPage());
  const [weather, setWeather] = useState<DeskWeatherResponse | null>(() => loadCachedWeather());
  const [loading, setLoading] = useState(() => loadCachedFrontPage() === null);
  const [liveSports, setLiveSports] = useState(false);
  const [pushingTg, setPushingTg] = useState(false);
  const [nudgeFilter, setNudgeFilter] = useState<"all" | "alerts" | "sparks">("all");
  const [sparkRatings, setSparkRatings] = useState<Record<number, number>>({});
  const [generatingNote, setGeneratingNote] = useState(false);
  const [photoActionBusy, setPhotoActionBusy] = useState<"" | "skip" | "reject">("");
  const [greatReadBusy, setGreatReadBusy] = useState<"" | "cycle" | "refresh">("");
  const [bookmarkBusyId, setBookmarkBusyId] = useState("");
  const [greatReadImgFailed, setGreatReadImgFailed] = useState(false);
  const [greatReadTopic, setGreatReadTopic] = useState<GreatReadTopic>("All");
  const [activeReadArticle, setActiveReadArticle] = useState<GreatReadArticle | null>(null);
  const greatReadAutoFetchedRef = useRef(false);
  const [statusMsg, setStatusMsg] = useState("");
  const [errMsg, setErrMsg] = useState("");
  const [noteErr, setNoteErr] = useState("");
  const [toolsOpen, setToolsOpen] = useState(false);
  const toolsPopoverRef = useRef<HTMLDivElement | null>(null);
  const [quickTaskTitle, setQuickTaskTitle] = useState("");
  const [creatingTask, setCreatingTask] = useState(false);
  const [familyMode, setFamilyMode] = useState<boolean>(() => {
    try {
      return localStorage.getItem("credenza_frontpage_family_mode") === "1";
    } catch {
      return false;
    }
  });
  const toggleFamilyMode = () => {
    setFamilyMode((prev) => {
      const next = !prev;
      try {
        localStorage.setItem("credenza_frontpage_family_mode", next ? "1" : "0");
      } catch {
        // ignore storage errors
      }
      return next;
    });
  };

  // Spoken briefing player state
  const [audioOpen, setAudioOpen] = useState(false);
  const [audioVoice, setAudioVoice] = useState<AudioVoiceChoice>("Charon");
  const [audioLoading, setAudioLoading] = useState(false);
  const [audioPlaying, setAudioPlaying] = useState(false);
  const [audioCurrentSec, setAudioCurrentSec] = useState(0);
  const [audioDurationSec, setAudioDurationSec] = useState(0);
  const [audioRate, setAudioRate] = useState<1 | 1.25 | 1.5>(1);
  const [audioStatusNote, setAudioStatusNote] = useState("");
  const [audioErr, setAudioErr] = useState("");
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [loadedVoice, setLoadedVoice] = useState<AudioVoiceChoice | null>(null);
  const audioElemRef = useRef<HTMLAudioElement | null>(null);
  const audioUrlRef = useRef<string | null>(null);
  const [photoImgFailed, setPhotoImgFailed] = useState(false);

  useEffect(() => {
    if (!toolsOpen) return;
    const onPointerDown = (ev: MouseEvent) => {
      if (toolsPopoverRef.current && !toolsPopoverRef.current.contains(ev.target as Node)) {
        setToolsOpen(false);
      }
    };
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") setToolsOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [toolsOpen]);

  const mergeGreatReadsState = useCallback((nextGr: DailyBriefingGreatReads) => {
    setData((prev) => {
      if (!prev) return prev;
      const merged = { ...prev, great_reads: nextGr };
      try {
        localStorage.setItem(FRONT_PAGE_CACHE_KEY, JSON.stringify(merged));
      } catch {
        // ignore storage errors
      }
      return merged;
    });
  }, []);

  const broadcastTasksChanged = () => {
    if (typeof BroadcastChannel !== "undefined") {
      try {
        const ch = new BroadcastChannel("credenza-companion");
        ch.postMessage({ type: "tasks_changed" });
        ch.close();
      } catch {
        // ignore
      }
    }
  };

  const handleCompleteFrontPageTask = async (taskId: number) => {
    try {
      await metisApi.updateTask(taskId, { status: "done" });
      setData((prev) => {
        if (!prev?.suite?.tasks) return prev;
        const filterOut = <T extends { id: number }>(arr?: T[]) => (arr || []).filter((x) => x.id !== taskId);
        return {
          ...prev,
          suite: {
            ...prev.suite,
            tasks: {
              ...prev.suite.tasks,
              open_count: Math.max(0, (prev.suite.tasks.open_count || 1) - 1),
              pinned_today_items: filterOut(prev.suite.tasks.pinned_today_items),
              top_three_items: filterOut(prev.suite.tasks.top_three_items),
              overdue_items: filterOut(prev.suite.tasks.overdue_items),
              due_today_items: filterOut(prev.suite.tasks.due_today_items),
              todos: filterOut(prev.suite.tasks.todos),
            },
          },
        };
      });
      broadcastTasksChanged();
    } catch {
      // non-fatal
    }
  };

  const handleCreateQuickTask = async (ev: React.FormEvent) => {
    ev.preventDefault();
    const title = quickTaskTitle.trim();
    if (!title || creatingTask) return;
    setCreatingTask(true);
    try {
      const res = await metisApi.createTask({ title, priority: 2 });
      const created = res.task;
      setQuickTaskTitle("");
      setData((prev) => {
        if (!prev?.suite) return prev;
        const curTasks = prev.suite.tasks || {
          open_count: 0,
          overdue_count: 0,
          due_today_count: 0,
          upcoming_count: 0,
          todo_count: 0,
          pinned_today_items: [],
          top_three_items: [],
          overdue_items: [],
          due_today_items: [],
          upcoming_items: [],
          todos: [],
        };
        const newItem = {
          id: created.id,
          title: created.title,
          due_at: created.due_at || null,
          is_overdue: false,
          priority: created.priority,
          app_tag: created.app_tag || undefined,
          pinned_today: created.pinned_today,
        };
        const nextTodos = [newItem, ...(curTasks.todos || []).filter((x) => x.id !== created.id)];
        const nextTop =
          curTasks.top_three_items && curTasks.top_three_items.length > 0
            ? [newItem, ...curTasks.top_three_items.filter((x) => x.id !== created.id)]
            : curTasks.top_three_items;
        const merged = {
          ...prev,
          suite: {
            ...prev.suite,
            tasks: {
              ...curTasks,
              open_count: (curTasks.open_count || 0) + 1,
              todo_count: (curTasks.todo_count || 0) + 1,
              top_three_items: nextTop,
              todos: nextTodos,
            },
          },
        };
        try {
          localStorage.setItem(FRONT_PAGE_CACHE_KEY, JSON.stringify(merged));
        } catch {
          // ignore
        }
        return merged;
      });
      broadcastTasksChanged();
    } catch {
      setErrMsg("Could not add quick task.");
    } finally {
      setCreatingTask(false);
    }
  };

  const loadBriefing = useCallback(
    async (withLiveSports = liveSports, force = false) => {
      setLoading(true);
      setErrMsg("");
      try {
        const res = await coreApi.getDailyBriefing(withLiveSports, force);
        setData(res);
        try {
          localStorage.setItem(FRONT_PAGE_CACHE_KEY, JSON.stringify(res));
        } catch {
          // ignore storage quota errors
        }
      } catch (err) {
        setErrMsg(err instanceof Error ? err.message : "Failed to load Front Page briefing");
      } finally {
        setLoading(false);
      }
    },
    [liveSports]
  );

  useEffect(() => {
    void loadBriefing(false, false);
    coreApi
      .getDeskWeather({})
      .then((nextWeather) => {
        setWeather(nextWeather);
        try {
          localStorage.setItem(FRONT_PAGE_WEATHER_CACHE_KEY, JSON.stringify(nextWeather));
        } catch {
          // ignore storage quota errors
        }
      })
      .catch(() => {
        // Optional weather readout; omit cleanly if unavailable
      });
    const onTasksChanged = () => {
      void loadBriefing(false, false);
    };
    window.addEventListener("credenza:tasks-changed", onTasksChanged);
    return () => window.removeEventListener("credenza:tasks-changed", onTasksChanged);
  }, []);

  const stopAudioPlayback = useCallback((clearLoaded = false) => {
    const el = audioElemRef.current;
    if (el) {
      el.pause();
      if (clearLoaded) el.removeAttribute("src");
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        // ignore speech synthesis cleanup errors
      }
    }
    setAudioPlaying(false);
    if (clearLoaded) {
      if (audioUrlRef.current) {
        URL.revokeObjectURL(audioUrlRef.current);
        audioUrlRef.current = null;
      }
      setAudioUrl(null);
      setLoadedVoice(null);
      setAudioCurrentSec(0);
      setAudioDurationSec(0);
    }
  }, []);

  useEffect(() => {
    return () => {
      stopAudioPlayback(true);
    };
  }, [stopAudioPlayback]);

  useEffect(() => {
    setPhotoImgFailed(false);
  }, [data?.photos?.featured?.id]);

  useEffect(() => {
    setGreatReadImgFailed(false);
  }, [data?.great_reads?.featured?.id, greatReadTopic]);

  useEffect(() => {
    if (!data || greatReadAutoFetchedRef.current) return;
    const gr = data.great_reads;
    if (!gr || !gr.featured || gr.stale) {
      greatReadAutoFetchedRef.current = true;
      coreApi
        .getDailyBriefingGreatReads(false)
        .then((nextGr) => {
          setData((prev) => {
            if (!prev) return prev;
            const merged = { ...prev, great_reads: nextGr };
            try {
              localStorage.setItem(FRONT_PAGE_CACHE_KEY, JSON.stringify(merged));
            } catch {
              // ignore storage errors
            }
            return merged;
          });
        })
        .catch(() => {
          // Great Read auto-hydration is best-effort
        });
    }
  }, [data]);

  useEffect(() => {
    const onLockChanged = () => {
      setNoteErr("");
      stopAudioPlayback(true);
      try {
        localStorage.removeItem(FRONT_PAGE_CACHE_KEY);
      } catch {
        // ignore storage errors
      }
      void loadBriefing(liveSports, true);
    };
    window.addEventListener("alpha:lock-changed", onLockChanged);
    return () => window.removeEventListener("alpha:lock-changed", onLockChanged);
  }, [loadBriefing, liveSports, stopAudioPlayback]);

  const handleLoadLiveSports = () => {
    setLiveSports(true);
    void loadBriefing(true, false);
  };

  const handleToggleGreatReadBookmark = useCallback(
    async (art: GreatReadArticle) => {
      if (!art?.id || bookmarkBusyId) return;
      setBookmarkBusyId(art.id);
      try {
        const nextGr = await coreApi.toggleGreatReadBookmark(art);
        mergeGreatReadsState(nextGr);
      } catch {
        // ignore transient errors
      } finally {
        setBookmarkBusyId("");
      }
    },
    [bookmarkBusyId, mergeGreatReadsState]
  );

  const handleHideGreatRead = useCallback(
    async (articleId: string) => {
      if (!articleId || bookmarkBusyId) return;
      setBookmarkBusyId(articleId);
      try {
        const nextGr = await coreApi.updateGreatReadState(articleId, "hide");
        setGreatReadImgFailed(false);
        mergeGreatReadsState(nextGr);
      } catch {
        // ignore transient errors
      } finally {
        setBookmarkBusyId("");
      }
    },
    [bookmarkBusyId, mergeGreatReadsState]
  );

  const handleMarkedReadLocally = useCallback((articleId: string) => {
    if (!articleId) return;
    setData((prev) => {
      if (!prev?.great_reads) return prev;
      const markItem = (it: GreatReadArticle | null) =>
        it && it.id === articleId ? { ...it, read: true } : it;
      const nextGr: DailyBriefingGreatReads = {
        ...prev.great_reads,
        featured: markItem(prev.great_reads.featured),
        more_reads: (prev.great_reads.more_reads || []).map((it) => markItem(it)!),
        articles: (prev.great_reads.articles || []).map((it) => markItem(it)!),
        saved_articles: (prev.great_reads.saved_articles || []).map((it) => markItem(it)!),
      };
      const merged = { ...prev, great_reads: nextGr };
      try {
        localStorage.setItem(FRONT_PAGE_CACHE_KEY, JSON.stringify(merged));
      } catch {
        // ignore
      }
      return merged;
    });
  }, []);

  const handleCycleGreatRead = async () => {
    if (greatReadBusy) return;
    setGreatReadBusy("cycle");
    try {
      const nextGr = await coreApi.cycleDailyBriefingGreatRead();
      setGreatReadImgFailed(false);
      setData((prev) => {
        if (!prev) return prev;
        const merged = { ...prev, great_reads: nextGr };
        try {
          localStorage.setItem(FRONT_PAGE_CACHE_KEY, JSON.stringify(merged));
        } catch {
          // ignore
        }
        return merged;
      });
    } catch {
      // ignore transient errors
    } finally {
      setGreatReadBusy("");
    }
  };

  const handleRefreshGreatReads = async () => {
    if (greatReadBusy) return;
    setGreatReadBusy("refresh");
    try {
      const nextGr = await coreApi.getDailyBriefingGreatReads(true);
      setGreatReadImgFailed(false);
      setData((prev) => {
        if (!prev) return prev;
        const merged = { ...prev, great_reads: nextGr };
        try {
          localStorage.setItem(FRONT_PAGE_CACHE_KEY, JSON.stringify(merged));
        } catch {
          // ignore
        }
        return merged;
      });
    } catch {
      // ignore transient errors
    } finally {
      setGreatReadBusy("");
    }
  };

  const handlePushTelegram = async () => {
    setPushingTg(true);
    setStatusMsg("");
    setErrMsg("");
    try {
      const res = await coreApi.sendDailyBriefingTelegram(liveSports);
      if (res.ok) {
        setStatusMsg(
          `Dispatched Credenza Chronicle edition to Telegram (${res.sent_chunks} message${
            res.sent_chunks === 1 ? "" : "s"
          }).`
        );
      } else {
        setErrMsg(res.skipped || "Telegram push skipped — check Telegram config in Metis settings.");
      }
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Telegram push failed");
    } finally {
      setPushingTg(false);
    }
  };

  const handleGenerateEditorial = async (force = false) => {
    setGeneratingNote(true);
    setNoteErr("");
    try {
      const note: DailyBriefingEditorialNote = await coreApi.generateDailyBriefingEditorsNote({
        force,
        liveSports,
        provider: "auto",
      });
      setData((prev) => (prev ? { ...prev, editorial: note } : prev));
    } catch (err) {
      setNoteErr(err instanceof Error ? err.message : "Unable to generate Editor's Note");
    } finally {
      setGeneratingNote(false);
    }
  };

  const handlePhotoAction = async (action: "skip" | "reject") => {
    const featuredId = data?.photos?.featured?.id;
    if (!featuredId || photoActionBusy) return;
    setPhotoActionBusy(action);
    try {
      const updatedPhotos = await coreApi.actOnDailyBriefingPhoto(featuredId, action);
      setData((prev) => (prev ? { ...prev, photos: updatedPhotos } : prev));
      setPhotoImgFailed(false);
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Unable to update Front Page photo");
    } finally {
      setPhotoActionBusy("");
    }
  };

  const playBrowserSpeech = useCallback(
    async (rateOverride?: number) => {
      if (typeof window === "undefined" || !("speechSynthesis" in window)) {
        setAudioErr("Browser speech synthesis is unavailable in this browser.");
        return;
      }
      setAudioLoading(true);
      setAudioErr("");
      try {
        const res = await coreApi.getDailyBriefingSpokenScript(liveSports);
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance(res.script);
        utter.rate = rateOverride ?? audioRate;
        utter.onstart = () => setAudioPlaying(true);
        utter.onend = () => setAudioPlaying(false);
        utter.onerror = () => setAudioPlaying(false);
        setLoadedVoice("Browser");
        setAudioStatusNote("Instant browser voice");
        setAudioPlaying(true);
        window.speechSynthesis.speak(utter);
      } catch (err) {
        setAudioErr(err instanceof Error ? err.message : "Unable to start browser voice.");
        setAudioPlaying(false);
      } finally {
        setAudioLoading(false);
      }
    },
    [liveSports, audioRate]
  );

  const startOrSwitchAudio = useCallback(
    async (targetVoice: AudioVoiceChoice, force = false) => {
      setAudioOpen(true);
      setAudioVoice(targetVoice);
      setAudioErr("");

      if (targetVoice === "Browser") {
        stopAudioPlayback(true);
        await playBrowserSpeech();
        return;
      }

      if (!force && loadedVoice === targetVoice && audioUrlRef.current && audioElemRef.current) {
        if (typeof window !== "undefined" && "speechSynthesis" in window) {
          window.speechSynthesis.cancel();
        }
        try {
          audioElemRef.current.playbackRate = audioRate;
          await audioElemRef.current.play();
          setAudioPlaying(true);
        } catch {
          setAudioErr("Click Play to start audio playback.");
        }
        return;
      }

      stopAudioPlayback(true);
      setAudioLoading(true);
      setAudioStatusNote(`Synthesizing ${targetVoice}...`);
      try {
        const res = await coreApi.fetchDailyBriefingAudio({
          voice: targetVoice,
          force,
          liveSports,
        });
        const nextUrl = URL.createObjectURL(res.blob);
        audioUrlRef.current = nextUrl;
        setAudioUrl(nextUrl);
        setLoadedVoice(targetVoice);
        setAudioStatusNote(`${res.voice} · ${res.cached ? "cached today" : res.model}`);
        window.setTimeout(() => {
          const el = audioElemRef.current;
          if (!el) return;
          el.playbackRate = audioRate;
          el.play()
            .then(() => setAudioPlaying(true))
            .catch(() => setAudioPlaying(false));
        }, 40);
      } catch (err) {
        const msg = err instanceof Error ? err.message : "Studio TTS unavailable";
        setAudioVoice("Browser");
        setAudioErr(`${msg} — switched to instant browser voice.`);
        await playBrowserSpeech();
      } finally {
        setAudioLoading(false);
      }
    },
    [audioRate, liveSports, loadedVoice, playBrowserSpeech, stopAudioPlayback]
  );

  const handleListenButtonClick = () => {
    if (!audioOpen) {
      void startOrSwitchAudio(audioVoice, false);
    } else if (audioPlaying) {
      if (audioVoice === "Browser" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      } else {
        audioElemRef.current?.pause();
      }
      setAudioPlaying(false);
    } else {
      void startOrSwitchAudio(audioVoice, false);
    }
  };

  const handleTogglePlayPause = () => {
    if (audioVoice === "Browser") {
      if (audioPlaying && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
        setAudioPlaying(false);
      } else {
        void playBrowserSpeech();
      }
      return;
    }
    const el = audioElemRef.current;
    if (!el || !audioUrl) {
      void startOrSwitchAudio(audioVoice, false);
      return;
    }
    if (audioPlaying) {
      el.pause();
      setAudioPlaying(false);
    } else {
      el.playbackRate = audioRate;
      el.play()
        .then(() => setAudioPlaying(true))
        .catch(() => setAudioErr("Unable to resume audio."));
    }
  };

  const handleCycleAudioRate = () => {
    const nextRate: 1 | 1.25 | 1.5 = audioRate === 1 ? 1.25 : audioRate === 1.25 ? 1.5 : 1;
    setAudioRate(nextRate);
    if (audioElemRef.current) {
      audioElemRef.current.playbackRate = nextRate;
    }
    if (audioVoice === "Browser" && audioPlaying) {
      void playBrowserSpeech(nextRate);
    }
  };

  const deterministicLead = useMemo(() => buildDeterministicLead(data), [data]);

  if (loading && !data) {
    return (
      <main className="flex-1 px-4 py-6 lg:px-8 max-w-[1600px] w-full mx-auto">
        <div className="py-20 text-center font-broadsheet-body text-sm italic text-slate-400">
          Typesetting The Credenza Chronicle...
        </div>
      </main>
    );
  }

  const meta = data?.meta;
  const alpha = data?.alpha;
  const bc = data?.briefcase;
  const chef = data?.chef;
  const wr = data?.watchroom;
  const trips = data?.trips;
  const photos = data?.photos;
  const games = data?.games;
  const editorial = data?.editorial;
  const greatReads = data?.great_reads;
  const greatPool: GreatReadArticle[] = (() => {
    if (greatReads?.articles && greatReads.articles.length > 0) {
      return greatReads.articles;
    }
    const items: GreatReadArticle[] = [];
    if (greatReads?.featured) items.push(greatReads.featured);
    for (const art of greatReads?.more_reads || []) {
      if (!items.some((x) => x.id === art.id)) items.push(art);
    }
    return items;
  })();
  const savedGreatReads: GreatReadArticle[] = greatReads?.saved_articles || [];
  const savedIdSet = new Set(savedGreatReads.map((a) => a.id));
  const filteredGreatPool =
    greatReadTopic === "All"
      ? greatPool
      : greatReadTopic === "Saved"
      ? savedGreatReads
      : greatPool.filter((art) => (art.topic || "") === greatReadTopic);
  const greatFeatured =
    greatReadTopic === "All" ? greatReads?.featured || filteredGreatPool[0] || null : filteredGreatPool[0] || null;
  const greatMore =
    greatReadTopic === "All"
      ? greatReads?.more_reads || []
      : filteredGreatPool.slice(1, 4);
  const suite = data?.suite;
  const topTheaterDelta =
    bc?.theater_deltas && bc.theater_deltas.length > 0
      ? [...bc.theater_deltas].sort((a, b) => b.escalation_score - a.escalation_score)[0]
      : null;
  const editionLabel = getEditionLabel();

  const tapeQuotes = [...(alpha?.indices || []), ...(alpha?.commodities || [])];
  const editorialParagraphs = editorial?.body
    ? editorial.body
        .split(/\n\s*\n/)
        .map((p) => p.trim())
        .filter(Boolean)
    : [];

  return (
    <main className="flex-1 px-4 py-3 lg:px-8 lg:py-3.5 max-w-[1600px] w-full mx-auto space-y-3 text-slate-100">
      {/* 1. Broadsheet Masthead (2-Strip Chrome) */}
      <header className="space-y-1.5">
        <div className="broadsheet-double-rule grid grid-cols-1 lg:grid-cols-12 items-end gap-2.5 pb-2.5">
          <div className="lg:col-span-3 flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-[11px] uppercase tracking-[0.14em] text-slate-400">
            <span className="font-semibold text-amber-300/90">
              {familyMode ? "Family Edition" : editionLabel}
            </span>
            <span className="text-slate-600">·</span>
            <span className="text-slate-200 font-medium normal-case tracking-normal">
              {meta?.date_label || "Today"}
            </span>
            {loading && data && (
              <span className="inline-flex items-center gap-1 text-[10px] text-cyan-300/90 font-mono normal-case tracking-normal">
                <Loader2 className="h-2.5 w-2.5 animate-spin" />
                Syncing
              </span>
            )}
            {weather && (
              <span className="inline-flex items-center gap-1 text-slate-300 normal-case tracking-normal w-full pt-0.5">
                <Cloud className="h-3.5 w-3.5 text-sky-400 shrink-0" />
                <span className="font-mono font-semibold text-slate-100 tabular-nums">
                  {Math.round(weather.temp_f)}°F
                </span>
                <span className="text-slate-400 truncate">
                  {weather.condition} · {weather.location_label}
                </span>
              </span>
            )}
          </div>

          <div className="lg:col-span-6 text-center space-y-0.5">
            <div className="inline-flex items-center justify-center gap-2.5">
              <CredenzaLogo size={28} badge className="shrink-0" />
              <h1 className="font-broadsheet-display text-3xl sm:text-4xl lg:text-[2.55rem] font-bold tracking-tight text-slate-50 leading-none">
                THE CREDENZA CHRONICLE
              </h1>
            </div>
            <p className="font-broadsheet-body text-[11px] italic text-slate-400">
              {familyMode
                ? "Home & Family Broadsheet · Photos, Kitchen, Games, Sports & Trips"
                : "“All the Signal Fit to Command” · Personal Broadsheet"}
            </p>
          </div>

          <div className="lg:col-span-3 flex flex-wrap items-center lg:justify-end gap-1.5 no-print">
            <button
              type="button"
              onClick={toggleFamilyMode}
              title={
                familyMode
                  ? "Showing Family Edition (hides Markets, Alpha & OSINT Wire) — click for Full Edition"
                  : "Switch to Family Edition (Photos, Kitchen, Games, Sports & Trips)"
              }
              className={`inline-flex items-center gap-1 border px-2 py-1 text-[11px] font-semibold transition ${
                familyMode
                  ? "border-emerald-400/60 bg-emerald-500/20 text-emerald-200"
                  : "border-slate-700/80 bg-[#0d1424] text-slate-300 hover:border-emerald-500/50 hover:text-emerald-200"
              }`}
            >
              <span>{familyMode ? "Family" : "Full"}</span>
            </button>
            {!familyMode && meta?.alpha_locked && (
              <button
                type="button"
                onClick={() => onNavigateHash("#/home")}
                className="inline-flex items-center gap-1 border border-amber-500/40 bg-amber-500/10 px-2 py-1 text-[11px] font-semibold text-amber-200 hover:bg-amber-500/20 transition"
              >
                <Lock className="h-3 w-3" /> Locked
              </button>
            )}
            <button
              type="button"
              onClick={handleListenButtonClick}
              disabled={audioLoading}
              title="Listen to The Credenza Chronicle morning audio edition"
              className={`inline-flex items-center gap-1 border px-2.5 py-1 text-[11px] font-semibold transition ${
                audioPlaying
                  ? "border-cyan-400/60 bg-cyan-500/20 text-cyan-200"
                  : audioOpen
                  ? "border-slate-500 bg-slate-800 text-slate-100"
                  : "border-slate-700/80 bg-[#0d1424] text-slate-200 hover:border-cyan-500/50 hover:text-cyan-200"
              }`}
            >
              {audioLoading ? (
                <Loader2 className="h-3 w-3 animate-spin" />
              ) : audioPlaying ? (
                <Volume2 className="h-3 w-3 text-cyan-300 animate-pulse" />
              ) : (
                <Headphones className="h-3 w-3 text-cyan-400" />
              )}
              <span>{audioPlaying ? "Listening" : "Listen"}</span>
            </button>
            <button
              type="button"
              onClick={() => window.dispatchEvent(new CustomEvent("metis:toggle-drawer"))}
              className="inline-flex items-center gap-1 border border-amber-500/45 bg-amber-500/15 px-2.5 py-1 text-[11px] font-semibold text-amber-200 hover:bg-amber-500/25 transition"
            >
              <Sparkles className="h-3 w-3" /> Ask Metis
            </button>
            <div className="relative" ref={toolsPopoverRef}>
              <button
                type="button"
                onClick={() => setToolsOpen((v) => !v)}
                aria-expanded={toolsOpen}
                className="inline-flex items-center gap-1 border border-slate-700/80 bg-[#0d1424] px-2 py-1 text-[11px] font-medium text-slate-300 hover:border-slate-500 hover:text-white transition"
              >
                <Wrench className="h-3 w-3 text-slate-400" />
                <span>Tools</span>
                <ChevronDown className="h-3 w-3 text-slate-400" />
              </button>
              {toolsOpen && (
                <div className="absolute right-0 mt-1.5 w-52 z-30 border border-slate-700 bg-[#0b1220] shadow-xl p-1 space-y-0.5 text-[11px]">
                  <button
                    type="button"
                    disabled={loading}
                    onClick={() => {
                      setToolsOpen(false);
                      void loadBriefing(liveSports, true);
                    }}
                    className="w-full flex items-center justify-between px-2.5 py-1.5 text-left text-slate-200 hover:bg-slate-800/80 disabled:opacity-50"
                  >
                    <span className="inline-flex items-center gap-2">
                      <RefreshCw className={`h-3 w-3 text-cyan-400 ${loading ? "animate-spin" : ""}`} />
                      Refresh Snapshot
                    </span>
                  </button>
                  <button
                    type="button"
                    disabled={pushingTg || !meta?.telegram_ready}
                    onClick={() => {
                      setToolsOpen(false);
                      void handlePushTelegram();
                    }}
                    className="w-full flex items-center justify-between px-2.5 py-1.5 text-left text-emerald-300 hover:bg-slate-800/80 disabled:opacity-45"
                  >
                    <span className="inline-flex items-center gap-2">
                      <Send className="h-3 w-3" />
                      {pushingTg ? "Sending..." : "Dispatch to Telegram"}
                    </span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setToolsOpen(false);
                      window.dispatchEvent(new CustomEvent("metis:open-quickbar"));
                    }}
                    className="w-full flex items-center justify-between px-2.5 py-1.5 text-left text-slate-200 hover:bg-slate-800/80"
                  >
                    <span className="inline-flex items-center gap-2">
                      <Command className="h-3 w-3 text-amber-300" />
                      Metis Quick-Bar
                    </span>
                    <kbd className="font-mono text-[9.5px] px-1 bg-slate-900 border border-slate-700 text-slate-400">
                      Ctrl+Shift+K
                    </kbd>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setToolsOpen(false);
                      onNavigateHash("#/system");
                    }}
                    className="w-full flex items-center justify-between px-2.5 py-1.5 text-left text-slate-300 hover:bg-slate-800/80 border-t border-slate-800/80 mt-0.5 pt-1.5"
                  >
                    <span className="inline-flex items-center gap-2">
                      <Cpu className="h-3 w-3 text-slate-400" />
                      System Settings
                    </span>
                    <ArrowUpRight className="h-3 w-3 text-slate-500" />
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>
      </header>

      {/* 2. Unified Market Tape & Desk Status Rule */}
      {!familyMode && (
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1.5 border-b border-slate-800/90 pb-2 text-[11px]">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          {alpha?.locked ? (
            <button
              type="button"
              onClick={() => onNavigateHash("#/home")}
              className="inline-flex items-center gap-1.5 font-mono text-[11px] text-amber-300 hover:text-amber-200"
            >
              <Lock className="h-3 w-3" />
              <span>Markets &amp; Alpha Tape Redacted · Unlock →</span>
            </button>
          ) : tapeQuotes.length > 0 ? (
            <>
              {tapeQuotes.map((q) => {
                const pct = q.change_pct;
                const isPos = pct != null && pct >= 0;
                return (
                  <div key={q.symbol} className="inline-flex items-baseline gap-1 font-mono tabular-nums">
                    <span className="font-bold text-slate-300">{q.symbol}</span>
                    <span className="text-slate-100">{fmtPrice(q.price)}</span>
                    {pct != null && (
                      <span className={`text-[10px] font-semibold ${isPos ? "text-emerald-400" : "text-rose-400"}`}>
                        {fmtPct(pct)}
                      </span>
                    )}
                  </div>
                );
              })}
              {alpha?.regime && (
                <span className="text-[10px] uppercase tracking-[0.14em] text-slate-400 font-semibold border-l border-slate-800 pl-3">
                  <span className="text-cyan-300">{alpha.regime}</span>
                </span>
              )}
            </>
          ) : (
            <span className="text-[11px] text-slate-400 font-mono">
              Regime: {alpha?.regime || "Standby"} · Open Alpha to refresh market tape
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5 no-print">
          <button
            type="button"
            onClick={() => openQuickTodoSheet()}
            title="Quick-add a To-Do"
            className="inline-flex items-center gap-1 border border-emerald-500/40 bg-emerald-950/30 hover:bg-emerald-900/40 px-2 py-0.5 text-emerald-200 font-semibold transition"
          >
            <Plus className="h-3 w-3 text-emerald-300" />
            <span>Todo</span>
          </button>
          <button
            type="button"
            onClick={() =>
              window.dispatchEvent(new CustomEvent("metis:open-drawer", { detail: { tab: "tasks" } }))
            }
            className="inline-flex items-center gap-1 border border-cyan-500/35 bg-cyan-950/25 hover:bg-cyan-900/35 px-2 py-0.5 text-slate-200 transition"
          >
            <ListTodo className="h-3 w-3 text-cyan-300" />
            <span className="font-semibold">Focus</span>
            <span className="font-mono text-cyan-200">{suite?.tasks?.open_count ?? 0}</span>
            {(suite?.tasks?.overdue_count ?? 0) > 0 && (
              <span className="text-[10px] font-semibold text-rose-300">
                ({suite?.tasks?.overdue_count} late)
              </span>
            )}
          </button>

          {!alpha?.locked && (
            <button
              type="button"
              onClick={() => onNavigateHash("#/prebuy")}
              className="inline-flex items-center gap-1 border border-emerald-500/35 bg-emerald-950/25 hover:bg-emerald-900/35 px-2 py-0.5 text-slate-200 transition"
            >
              <Activity className="h-3 w-3 text-emerald-300" />
              <span className="font-semibold">Antechamber</span>
              <span className="font-mono text-emerald-200">
                {(alpha?.prebuy?.in_buy_zone_count ?? 0) > 0
                  ? `${alpha?.prebuy?.in_buy_zone_count} in zone`
                  : `${alpha?.portfolio?.holding_count ?? 0} pos`}
              </span>
            </button>
          )}

          <button
            type="button"
            onClick={() => onNavigateHash("#/sitroom/news")}
            className="inline-flex items-center gap-1 border border-rose-500/35 bg-rose-950/20 hover:bg-rose-900/30 px-2 py-0.5 text-slate-200 transition"
          >
            <Crosshair className="h-3 w-3 text-rose-300" />
            <span className="font-semibold">Hotspot</span>
            <span className="font-mono text-rose-200 capitalize">
              {topTheaterDelta
                ? `${topTheaterDelta.theater.replace(/_/g, " ")} (${topTheaterDelta.escalation_score})`
                : `${bc?.osint_triage?.watch_alert_count ?? 0} alerts`}
            </span>
          </button>

          <button
            type="button"
            onClick={() =>
              onNavigateHash(
                (chef?.expiring_soon_count ?? 0) > 0 ? "#/chef/tonight?use_expiring=1" : "#/chef/tonight"
              )
            }
            className="inline-flex items-center gap-1 border border-amber-500/35 bg-amber-950/20 hover:bg-amber-900/30 px-2 py-0.5 text-slate-200 transition"
          >
            <Utensils className="h-3 w-3 text-amber-300" />
            <span className="font-semibold">Chef</span>
            <span className="font-mono text-amber-200 truncate max-w-[140px]">
              {chef?.today_meals?.[0]?.title
                ? chef.today_meals[0].title
                : (chef?.expiring_soon_count ?? 0) > 0
                ? `${chef?.expiring_soon_count} expiring`
                : "Plan dinner"}
            </span>
          </button>

          <button
            type="button"
            onClick={() => window.dispatchEvent(new CustomEvent("metis:toggle-drawer"))}
            className="inline-flex items-center gap-1 border border-indigo-500/35 bg-indigo-950/20 hover:bg-indigo-900/30 px-2 py-0.5 text-slate-200 transition"
          >
            <Bell className="h-3 w-3 text-indigo-300" />
            <span className="font-semibold">Dispatches</span>
            <span className="font-mono text-indigo-200">{suite?.nudges?.length ?? 0}</span>
          </button>
        </div>
      </div>
      )}

      {statusMsg && (
        <div className="border-l-2 border-emerald-400 bg-emerald-950/30 px-3.5 py-2 text-xs text-emerald-200">
          {statusMsg}
        </div>
      )}
      {errMsg && (
        <div className="border-l-2 border-rose-400 bg-rose-950/30 px-3.5 py-2 text-xs text-rose-200">
          {errMsg}
        </div>
      )}

      {audioOpen && (
        <div className="border border-cyan-500/35 bg-[#0d1424] px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-3 text-xs no-print">
          <audio
            ref={audioElemRef}
            src={audioUrl || undefined}
            onTimeUpdate={(e) => setAudioCurrentSec(e.currentTarget.currentTime)}
            onLoadedMetadata={(e) => setAudioDurationSec(e.currentTarget.duration || 0)}
            onEnded={() => setAudioPlaying(false)}
          />
          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              disabled={audioLoading}
              onClick={handleTogglePlayPause}
              className="inline-flex h-7 w-7 items-center justify-center border border-cyan-500/50 bg-cyan-500/15 text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-50"
              title={audioPlaying ? "Pause briefing" : "Play briefing"}
            >
              {audioLoading ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : audioPlaying ? (
                <Pause className="h-3.5 w-3.5" />
              ) : (
                <Play className="h-3.5 w-3.5" />
              )}
            </button>

            <div className="flex items-center border border-slate-700/80 bg-slate-950/70 p-0.5 text-[10.5px]">
              {(["Charon", "Kore", "Browser"] as AudioVoiceChoice[]).map((v) => (
                <button
                  key={v}
                  type="button"
                  disabled={audioLoading}
                  onClick={() => void startOrSwitchAudio(v, false)}
                  className={`px-2 py-0.5 font-semibold transition ${
                    audioVoice === v
                      ? "bg-amber-500/20 text-amber-200 border border-amber-500/40"
                      : "text-slate-400 hover:text-slate-200 border border-transparent"
                  }`}
                >
                  {v}
                </button>
              ))}
            </div>

            {audioVoice !== "Browser" && (
              <div className="flex items-center gap-2">
                <input
                  type="range"
                  min={0}
                  max={Math.max(1, audioDurationSec || 1)}
                  step={0.25}
                  value={Math.min(audioCurrentSec, Math.max(1, audioDurationSec || 1))}
                  onChange={(e) => {
                    const t = Number(e.target.value);
                    setAudioCurrentSec(t);
                    if (audioElemRef.current) audioElemRef.current.currentTime = t;
                  }}
                  aria-label="Audio briefing timeline"
                  className="w-28 sm:w-40 accent-cyan-400 cursor-pointer"
                />
                <span className="font-mono text-[10.5px] text-slate-400 tabular-nums">
                  {fmtAudioTime(audioCurrentSec)} / {fmtAudioTime(audioDurationSec)}
                </span>
              </div>
            )}

            <button
              type="button"
              onClick={handleCycleAudioRate}
              className="border border-slate-700 bg-slate-900 px-1.5 py-0.5 font-mono text-[10.5px] text-slate-300 hover:border-slate-500"
              title="Playback speed"
            >
              {audioRate}x
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2.5 text-[11px]">
            {audioStatusNote && <span className="font-mono text-slate-400">{audioStatusNote}</span>}
            {audioErr && <span className="text-amber-300">{audioErr}</span>}
            {audioVoice !== "Browser" && (
              <button
                type="button"
                disabled={audioLoading}
                onClick={() => void startOrSwitchAudio(audioVoice, true)}
                className="inline-flex items-center gap-1 border border-slate-700 px-2 py-0.5 text-[10.5px] text-slate-300 hover:border-amber-500/40 hover:text-amber-200 disabled:opacity-50"
                title="Re-synthesize fresh audio"
              >
                <RefreshCw className={`h-2.5 w-2.5 ${audioLoading ? "animate-spin" : ""}`} />
                Redraw
              </button>
            )}
            <button
              type="button"
              onClick={() => {
                stopAudioPlayback(false);
                setAudioOpen(false);
              }}
              className="p-1 text-slate-400 hover:text-white"
              title="Close audio player"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}

      {/* 5. NYT-Style Broadsheet Grid (Main 8 cols + Right Rail 4 cols) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 lg:gap-0 lg:divide-x lg:divide-slate-800/90 border-b border-slate-800 pb-6">
        {/* MAIN EDITORIAL COLUMN (8 cols) */}
        <div className="lg:col-span-8 lg:pr-7 space-y-6">
          {/* Spread 1 (Above the Fold): Lead Story + Hero Darkroom Photograph */}
          <div className="grid grid-cols-1 md:grid-cols-12 gap-6 items-start">
            <article className="md:col-span-7 space-y-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-[10.5px] font-bold uppercase tracking-[0.2em] text-amber-300">
                  {editorial ? "Managing Editor's Desk" : deterministicLead.kicker}
                </span>
                {editorial ? (
                  <div className="flex flex-wrap items-center gap-2 text-[10.5px] text-slate-400">
                    {fmtEditorialTimestamp(editorial.generated_at) && (
                      <span
                        className="inline-flex items-center gap-1 font-mono text-slate-300"
                        title={editorial.generated_at}
                      >
                        <Clock className="h-3 w-3 text-amber-400/80" />
                        {fmtEditorialTimestamp(editorial.generated_at)}
                      </span>
                    )}
                    <button
                      type="button"
                      disabled={generatingNote}
                      onClick={() => void handleGenerateEditorial(true)}
                      title={`Regenerate Editor's Note (${editorial.model || editorial.provider})`}
                      className="inline-flex items-center gap-1 border border-slate-700 bg-slate-900 px-2 py-0.5 text-[10.5px] font-medium text-slate-300 hover:border-amber-500/40 hover:text-amber-200 disabled:opacity-50"
                    >
                      <RefreshCw className={`h-2.5 w-2.5 ${generatingNote ? "animate-spin" : ""}`} />
                      Regenerate
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    disabled={generatingNote}
                    onClick={() => void handleGenerateEditorial(false)}
                    className="inline-flex items-center gap-1.5 border border-amber-500/50 bg-amber-500/15 px-3 py-1 text-[11px] font-bold text-amber-200 hover:bg-amber-500/25 disabled:opacity-50 transition"
                  >
                    <Sparkles className={`h-3 w-3 ${generatingNote ? "animate-pulse" : ""}`} />
                    {generatingNote ? "Drafting Editor's Note..." : "Generate Editor's Note"}
                  </button>
                )}
              </div>

              {noteErr && (
                <div className="border-l-2 border-rose-400 bg-rose-950/30 px-3 py-2 text-xs text-rose-200">
                  {noteErr}
                </div>
              )}

              {editorial ? (
                <div className="space-y-3">
                  <h2 className="font-broadsheet-display text-2xl sm:text-[2rem] font-bold text-white leading-[1.12]">
                    {editorial.headline}
                  </h2>
                  {editorial.deck && (
                    <p className="font-broadsheet-body text-base italic text-slate-300 leading-snug border-b border-slate-800/80 pb-3">
                      {editorial.deck}
                    </p>
                  )}
                  <div className="font-broadsheet-body text-[14.5px] leading-relaxed text-slate-200 space-y-3">
                    {editorialParagraphs.map((para, idx) => (
                      <p key={idx} className={idx === 0 ? "broadsheet-dropcap" : undefined}>
                        {para}
                      </p>
                    ))}
                  </div>
                  {editorial.bullets.length > 0 && (
                    <ul className="border-t border-slate-800/80 pt-3 space-y-1.5 text-xs text-slate-300">
                      {editorial.bullets.map((b, i) => (
                        <li key={i} className="flex items-start gap-2">
                          <span className="mt-1.5 h-1.5 w-1.5 rounded-full bg-amber-400 shrink-0" />
                          <span>{b}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              ) : (
                <div className="space-y-3">
                  <h2 className="font-broadsheet-display text-2xl sm:text-[2rem] font-bold text-white leading-[1.12]">
                    {deterministicLead.headline}
                  </h2>
                  <p className="font-broadsheet-body text-sm sm:text-[15.5px] italic text-slate-300 leading-snug border-b border-slate-800/80 pb-3">
                    {deterministicLead.deck}
                  </p>
                  {deterministicLead.paragraphs.length > 0 && (
                    <div className="font-broadsheet-body text-[14.5px] leading-relaxed text-slate-200 space-y-3">
                      {deterministicLead.paragraphs.map((p, idx) => (
                        <p key={idx} className={idx === 0 ? "broadsheet-dropcap" : undefined}>
                          {p}
                        </p>
                      ))}
                    </div>
                  )}
                  {deterministicLead.bullets.length > 0 && (
                    <ul className="border-t border-slate-800/80 pt-3 space-y-1.5 text-xs text-slate-300">
                      {deterministicLead.bullets.map((b, i) => (
                        <li key={i} className="flex items-start gap-2">
                          <span className="mt-1.5 h-1.5 w-1.5 rounded-full bg-amber-400 shrink-0" />
                          <span>{b}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </article>

            {/* Above-the-Fold Hero Photograph */}
            <aside className="md:col-span-5 md:border-l md:border-slate-800/80 md:pl-5 space-y-2.5">
              <div className="flex items-center justify-between border-b border-slate-800 pb-1.5">
                <div className="flex items-center gap-1.5 text-[10.5px] font-bold uppercase tracking-[0.16em] text-amber-200">
                  <Camera className="h-3.5 w-3.5 text-amber-400" />
                  <span>From the Darkroom</span>
                </div>
                <div className="flex items-center gap-2">
                  {(photos?.on_this_day_count ?? 0) > 1 && (
                    <button
                      type="button"
                      onClick={() => onNavigateHash("#/photos/explore")}
                      className="text-[10px] px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-amber-200 hover:bg-amber-500/25 font-semibold"
                    >
                      +{photos!.on_this_day_count! - 1} OTD
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => onNavigateHash("#/photos/explore")}
                    className="text-[11px] text-slate-400 hover:text-amber-200 inline-flex items-center gap-0.5"
                  >
                    Explore <ArrowUpRight className="h-3 w-3" />
                  </button>
                </div>
              </div>

              {photos?.featured ? (
                <div className="space-y-2">
                  <button
                    type="button"
                    onClick={() => {
                      const ym = (photos.featured?.captured_date || "").slice(0, 7);
                      const params = new URLSearchParams({ id: String(photos.featured!.id) });
                      if (/^\d{4}-\d{2}$/.test(ym)) params.set("ym", ym);
                      onNavigateHash(`#/photos/timeline?${params.toString()}`);
                    }}
                    className="w-full block text-left group p-1.5 border border-slate-600/80 bg-[#0f172a] ring-1 ring-inset ring-amber-400/20 shadow-[0_8px_24px_rgba(0,0,0,0.45)] hover:border-amber-400/55 transition-colors overflow-hidden"
                  >
                    {!photoImgFailed ? (
                      <div className="relative aspect-[4/3] w-full bg-slate-950 border border-slate-700/80 overflow-hidden">
                        <img
                          src={photos.featured.thumb_url}
                          alt={photos.featured.ai_caption || photos.featured.filename}
                          onError={() => setPhotoImgFailed(true)}
                          className="h-full w-full object-cover group-hover:scale-[1.02] transition-transform duration-300"
                        />
                        <span className="absolute top-2 left-2 bg-slate-950/85 border border-amber-500/40 px-2 py-0.5 text-[9.5px] font-bold uppercase tracking-wider text-amber-200">
                          {photos.featured.mode === "on_this_day" && photos.featured.years_ago
                            ? `On This Day · ${photos.featured.years_ago} Yr${photos.featured.years_ago === 1 ? "" : "s"} Ago`
                            : "Archive Selection"}
                        </span>
                      </div>
                    ) : (
                      <div className="aspect-[4/3] w-full bg-slate-950 border border-slate-700/80 flex flex-col items-center justify-center text-slate-500 gap-1.5 p-4">
                        <Camera className="h-6 w-6 text-slate-600" />
                        <span className="text-[11px]">{photos.featured.filename}</span>
                      </div>
                    )}
                  </button>
                  <div className="space-y-1">
                    <div className="font-broadsheet-body text-xs italic text-slate-200 leading-snug line-clamp-2">
                      {photos.featured.ai_caption || photos.featured.filename}
                    </div>
                    <div className="flex items-center justify-between text-[10.5px] text-slate-400 font-mono">
                      <span>{photos.featured.location_label || "Personal Archive"}</span>
                      <span>{photos.featured.captured_date}</span>
                    </div>
                    <div className="text-[10px] font-broadsheet-body italic text-slate-500">
                      Photo · Darkroom Personal Archive
                    </div>
                    <div className="pt-1 flex items-center justify-between gap-2 border-t border-slate-800/70 no-print">
                      <button
                        type="button"
                        disabled={Boolean(photoActionBusy)}
                        onClick={() => void handlePhotoAction("skip")}
                        title="Skip this photo for today and pick the next best shot"
                        className="inline-flex items-center gap-1 text-[10.5px] font-medium text-slate-400 hover:text-amber-200 disabled:opacity-45"
                      >
                        <RefreshCw className={`h-3 w-3 ${photoActionBusy === "skip" ? "animate-spin" : ""}`} />
                        <span>{photoActionBusy === "skip" ? "Swapping..." : "Next photo"}</span>
                      </button>
                      <button
                        type="button"
                        disabled={Boolean(photoActionBusy)}
                        onClick={() => void handlePhotoAction("reject")}
                        title="Mark this photo as rejected in Darkroom so it never surfaces on the Front Page"
                        className="inline-flex items-center gap-1 text-[10.5px] font-medium text-slate-500 hover:text-rose-300 disabled:opacity-45"
                      >
                        <EyeOff className="h-3 w-3" />
                        <span>{photoActionBusy === "reject" ? "Hiding..." : "Hide forever"}</span>
                      </button>
                    </div>
                  </div>
                </div>
              ) : (
                <div className="border border-slate-800 bg-[#0d1424] p-4 text-xs text-slate-400 flex items-center justify-between gap-2">
                  <span>No indexed photographs in Darkroom yet.</span>
                  <button
                    type="button"
                    onClick={() => onNavigateHash("#/photos/import")}
                    className="text-amber-300 font-semibold hover:underline shrink-0"
                  >
                    Import →
                  </button>
                </div>
              )}
            </aside>
          </div>

          {/* Spread 2: The Great Read (Free Curated Feature Article) */}
          <section className="border-t-2 border-slate-700/80 pt-5 space-y-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-1.5">
              <div className="flex items-center gap-2 text-[10.5px] font-bold uppercase tracking-[0.18em]">
                <BookOpen className="h-3.5 w-3.5 text-amber-400" />
                <span className="text-amber-300">The Great Read</span>
                {greatFeatured?.kicker && (
                  <>
                    <span className="text-slate-600">·</span>
                    <span className="text-slate-400">{greatFeatured.kicker}</span>
                  </>
                )}
              </div>
              <div className="flex items-center gap-2 text-[11px] no-print">
                {greatReadTopic === "All" && (greatReads?.pool_count ?? 0) > 1 && (
                  <button
                    type="button"
                    disabled={Boolean(greatReadBusy)}
                    onClick={() => void handleCycleGreatRead()}
                    title="Cycle to another curated article in today's reading pool"
                    className="inline-flex items-center gap-1 text-slate-300 hover:text-amber-200 disabled:opacity-45"
                  >
                    <span>
                      {greatReadBusy === "cycle"
                        ? "Next..."
                        : `Next Read (${((greatReads?.cursor ?? 0) % (greatReads?.pool_count || 1)) + 1}/${
                            greatReads?.pool_count ?? 1
                          })`}
                    </span>
                  </button>
                )}
                <button
                  type="button"
                  disabled={Boolean(greatReadBusy)}
                  onClick={() => void handleRefreshGreatReads()}
                  title="Pull latest free articles from Quanta, Nautilus, Works in Progress, Noema, Atlas Obscura, Aeon, Smithsonian, Ars Technica & Public Domain Review"
                  className="inline-flex items-center gap-1 border border-slate-700/80 bg-slate-900 px-2 py-0.5 text-[10.5px] text-slate-300 hover:border-amber-500/40 hover:text-amber-200 disabled:opacity-45"
                >
                  <RefreshCw className={`h-2.5 w-2.5 ${greatReadBusy === "refresh" ? "animate-spin" : ""}`} />
                  <span>{greatReadBusy === "refresh" ? "Pulling..." : "Pull Fresh"}</span>
                </button>
              </div>
            </div>

            {(greatPool.length > 0 || savedGreatReads.length > 0) && (
              <div className="flex flex-wrap items-center gap-1.5 no-print">
                {GREAT_READ_TOPICS.map((topic) => {
                  const count =
                    topic === "All"
                      ? greatPool.length
                      : topic === "Saved"
                      ? savedGreatReads.length
                      : greatPool.filter((a) => (a.topic || "") === topic).length;
                  const active = greatReadTopic === topic;
                  return (
                    <button
                      key={topic}
                      type="button"
                      disabled={topic !== "All" && topic !== "Saved" && count === 0}
                      onClick={() => setGreatReadTopic(topic)}
                      className={`inline-flex items-center gap-1 px-2 py-0.5 text-[10.5px] font-semibold uppercase tracking-[0.1em] border transition disabled:opacity-35 ${
                        active
                          ? "border-amber-500/60 bg-amber-500/15 text-amber-200"
                          : "border-slate-800 bg-[#0d1424] text-slate-400 hover:text-slate-200 hover:border-slate-700"
                      }`}
                    >
                      {topic === "Saved" && (
                        <Bookmark className={`h-2.5 w-2.5 ${count > 0 ? "text-amber-300 fill-amber-300/70" : ""}`} />
                      )}
                      {topic}
                      {count > 0 && <span className="ml-0.5 font-mono text-[9.5px] opacity-75">{count}</span>}
                    </button>
                  );
                })}
              </div>
            )}

            {greatFeatured ? (
              <div className="space-y-4">
                <div className="grid grid-cols-1 md:grid-cols-12 gap-5 items-start">
                  <div className="md:col-span-7 space-y-2">
                    <div className="flex flex-wrap items-center gap-2 text-[10.5px] uppercase tracking-[0.14em] text-slate-400">
                      <span className="font-bold text-cyan-300">{greatFeatured.source}</span>
                      {greatFeatured.topic && (
                        <>
                          <span className="text-slate-600">·</span>
                          <span className="text-amber-300/80">{greatFeatured.topic}</span>
                        </>
                      )}
                      {greatFeatured.author && (
                        <>
                          <span className="text-slate-600">·</span>
                          <span className="text-slate-300 normal-case tracking-normal">
                            By {greatFeatured.author}
                          </span>
                        </>
                      )}
                      <span className="text-slate-600">·</span>
                      <span className="font-mono text-amber-200/90">{greatFeatured.read_minutes} min read</span>
                      {greatFeatured.read && (
                        <span className="px-1.5 py-0.5 text-[9px] border border-slate-700 bg-slate-900 text-slate-400">
                          Read
                        </span>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={() => setActiveReadArticle(greatFeatured)}
                      className="block w-full text-left group space-y-2"
                    >
                      <h3 className="font-broadsheet-display text-xl sm:text-2xl font-bold text-slate-50 group-hover:text-amber-200 leading-snug transition">
                        {greatFeatured.title}
                      </h3>
                      {greatFeatured.deck && (
                        <p className="font-broadsheet-body text-[14px] text-slate-300 leading-relaxed line-clamp-3">
                          {greatFeatured.deck}
                        </p>
                      )}
                    </button>
                    <div className="flex flex-wrap items-center gap-2.5 pt-1 no-print">
                      <button
                        type="button"
                        onClick={() => setActiveReadArticle(greatFeatured)}
                        className="inline-flex items-center gap-1.5 border border-amber-500/45 bg-amber-500/15 hover:bg-amber-500/25 px-2.5 py-1 text-[11px] font-semibold text-amber-200 transition"
                      >
                        <BookOpen className="h-3 w-3" />
                        <span>Read Here</span>
                      </button>
                      <button
                        type="button"
                        disabled={bookmarkBusyId === greatFeatured.id}
                        onClick={() => void handleToggleGreatReadBookmark(greatFeatured)}
                        className={`inline-flex items-center gap-1 border px-2 py-1 text-[11px] font-semibold transition disabled:opacity-50 ${
                          (greatFeatured.saved || savedIdSet.has(greatFeatured.id))
                            ? "border-amber-400/50 bg-amber-500/15 text-amber-200"
                            : "border-slate-700/80 bg-[#0d1424] text-slate-300 hover:border-amber-500/40 hover:text-amber-200"
                        }`}
                        title={(greatFeatured.saved || savedIdSet.has(greatFeatured.id)) ? "Remove from Saved Reads" : "Bookmark to Saved Reads"}
                      >
                        <Bookmark
                          className={`h-3 w-3 ${
                            (greatFeatured.saved || savedIdSet.has(greatFeatured.id)) ? "fill-amber-300 text-amber-300" : ""
                          }`}
                        />
                        <span>{(greatFeatured.saved || savedIdSet.has(greatFeatured.id)) ? "Saved" : "Save"}</span>
                      </button>
                      {greatReadTopic !== "Saved" && (
                        <button
                          type="button"
                          disabled={bookmarkBusyId === greatFeatured.id}
                          onClick={() => void handleHideGreatRead(greatFeatured.id)}
                          className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-500 hover:text-rose-300 disabled:opacity-50 transition"
                          title="Hide this article from today's desk"
                        >
                          <EyeOff className="h-3 w-3" />
                          <span>Hide</span>
                        </button>
                      )}
                      <a
                        href={greatFeatured.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-400 hover:text-amber-200 transition ml-auto"
                      >
                        <span>{greatFeatured.source}</span>
                        <ArrowUpRight className="h-3 w-3" />
                      </a>
                    </div>
                  </div>

                  <div className="md:col-span-5">
                    <button
                      type="button"
                      onClick={() => setActiveReadArticle(greatFeatured)}
                      className="block w-full text-left group p-1.5 border border-slate-600/80 bg-[#0f172a] ring-1 ring-inset ring-amber-400/20 shadow-[0_8px_24px_rgba(0,0,0,0.45)] hover:border-amber-400/55 transition-colors overflow-hidden"
                    >
                      {greatFeatured.image_url && !greatReadImgFailed ? (
                        <div className="aspect-[16/10] w-full bg-slate-950 border border-slate-700/80 overflow-hidden">
                          <img
                            src={greatFeatured.image_url}
                            alt={greatFeatured.title}
                            onError={() => setGreatReadImgFailed(true)}
                            className="h-full w-full object-cover group-hover:scale-[1.02] transition-transform duration-300"
                          />
                        </div>
                      ) : (
                        <div className="aspect-[16/10] w-full bg-slate-950/90 p-4 flex flex-col justify-between border border-slate-800/70">
                          <span className="text-[10px] font-bold uppercase tracking-[0.18em] text-amber-300/80">
                            {greatFeatured.source} · {greatFeatured.kicker}
                          </span>
                          <div className="font-broadsheet-display text-sm font-bold text-slate-200 line-clamp-3">
                            {greatFeatured.title}
                          </div>
                          <span className="text-[10px] font-mono text-slate-400">
                            Free edition · {greatFeatured.read_minutes} min read
                          </span>
                        </div>
                      )}
                    </button>
                  </div>
                </div>

                {greatMore.length > 0 && (
                  <div className="border-t border-slate-800/80 pt-3 grid grid-cols-1 sm:grid-cols-3 gap-4 sm:divide-x sm:divide-slate-800/80">
                    {greatMore.slice(0, 3).map((art, idx) => {
                      const artSaved = Boolean(art.saved || savedIdSet.has(art.id));
                      return (
                        <div key={art.id} className={`space-y-1 ${idx > 0 ? "sm:pl-4" : ""}`}>
                          <div className="flex items-center justify-between gap-2 text-[10px] uppercase tracking-wider text-slate-400">
                            <span className="font-bold text-slate-300 truncate">{art.source}</span>
                            <div className="flex items-center gap-1.5 shrink-0">
                              {art.read && (
                                <span className="text-[9px] text-slate-500">Read</span>
                              )}
                              <span className="font-mono text-slate-500">{art.read_minutes}m</span>
                              <button
                                type="button"
                                disabled={bookmarkBusyId === art.id}
                                onClick={() => void handleToggleGreatReadBookmark(art)}
                                title={artSaved ? "Remove bookmark" : "Bookmark essay"}
                                className="text-slate-500 hover:text-amber-300 transition no-print"
                              >
                                <Bookmark
                                  className={`h-3 w-3 ${artSaved ? "fill-amber-300 text-amber-300" : ""}`}
                                />
                              </button>
                            </div>
                          </div>
                          <button
                            type="button"
                            onClick={() => setActiveReadArticle(art)}
                            className={`block w-full text-left font-broadsheet-body text-[12.5px] font-semibold leading-snug line-clamp-2 transition ${
                              art.read ? "text-slate-400 hover:text-amber-200" : "text-slate-200 hover:text-amber-200"
                            }`}
                          >
                            {art.title}
                          </button>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            ) : greatReadTopic === "Saved" ? (
              <div className="py-3 text-xs text-slate-400 italic">
                No bookmarked essays yet — click Save on any Great Read card or inside the Reader Edition.
              </div>
            ) : (
              <div className="py-3 flex items-center justify-between gap-3 text-xs text-slate-400 italic">
                <span>
                  {greatReadBusy
                    ? "Curating today's free reading list..."
                    : "Reading desk is idle — pull articles from Quanta, Atlas Obscura, Aeon & Smithsonian."}
                </span>
                <button
                  type="button"
                  disabled={Boolean(greatReadBusy)}
                  onClick={() => void handleRefreshGreatReads()}
                  className="not-italic text-[11px] font-semibold text-amber-300 hover:underline shrink-0"
                >
                  Fetch Reads →
                </button>
              </div>
            )}
          </section>

          {/* Spread 3: Sub-Grid Dispatches (World Wire + Theater Ledger | What's News · Metis) */}
          <div className={`border-t border-slate-700 pt-5 grid grid-cols-1 gap-6 ${familyMode ? "" : "md:grid-cols-2 md:divide-x md:divide-slate-800/90"}`}>
            {/* World & OSINT Wire + Theater Ledger */}
            {!familyMode && (
            <section className="space-y-4">
              <div className="space-y-3">
                <div className="flex items-center justify-between border-b border-slate-800 pb-1.5">
                  <div className="flex items-center gap-1.5 text-[10.5px] font-bold uppercase tracking-[0.16em] text-slate-200">
                    <ShieldAlert className="h-3.5 w-3.5 text-rose-400" />
                    <span>World &amp; Intelligence Wire</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => onNavigateHash("#/sitroom/news")}
                    className="text-[11px] text-slate-400 hover:text-rose-300 inline-flex items-center gap-0.5"
                  >
                    Wire <ArrowUpRight className="h-3 w-3" />
                  </button>
                </div>

                {bc?.osint_triage && (
                  <div className="text-[11px] text-slate-400 border-l-2 border-rose-500/45 pl-2.5 py-0.5">
                    <span className="font-semibold text-slate-200">
                      OSINT Triage: {bc.osint_triage.cluster_count} clusters · {bc.osint_triage.watch_alert_count} watch alerts
                    </span>
                    {bc.osint_triage.summary && (
                      <p className="mt-0.5 text-slate-400 line-clamp-2">{bc.osint_triage.summary}</p>
                    )}
                  </div>
                )}

                {bc?.top_headlines && bc.top_headlines.length > 0 ? (
                  <ul className="divide-y divide-slate-800/80 text-xs">
                    {bc.top_headlines.map((hl, idx) => (
                      <li key={idx} className="py-2 first:pt-0">
                        <div className="flex items-center gap-2 text-[10px] uppercase tracking-wider text-slate-500 mb-0.5">
                          {hl.source && <span className="text-slate-400 font-semibold">{hl.source}</span>}
                          {hl.theater && <span>· {hl.theater.replace(/_/g, " ")}</span>}
                          {hl.severity && (
                            <span
                              className={`ml-auto px-1 py-0.5 font-bold ${
                                hl.severity === "critical" || hl.severity === "high"
                                  ? "text-rose-300"
                                  : "text-slate-400"
                              }`}
                            >
                              {hl.severity}
                            </span>
                          )}
                        </div>
                        {hl.url ? (
                          <a
                            href={hl.url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="font-broadsheet-body text-slate-200 hover:text-amber-200 leading-snug block"
                          >
                            {hl.title}
                          </a>
                        ) : (
                          <div className="font-broadsheet-body text-slate-200 leading-snug">{hl.title}</div>
                        )}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-xs text-slate-400 leading-relaxed">
                    {bc?.domestic_headline || "No cached RSS wire items yet — open Briefcase OSINT Wire to pull latest dispatches."}
                  </p>
                )}
              </div>

              {/* Compact Theater Escalation Ledger */}
              <div className="space-y-2 pt-3 border-t border-slate-800/80">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-[0.16em] text-rose-300">
                    <Crosshair className="h-3 w-3" />
                    <span>Theater Ledger</span>
                    <span className="text-slate-500 font-mono">({bc?.watch_rules_count ?? 0} rules)</span>
                  </div>
                  <div className="flex items-center gap-2 text-[10.5px]">
                    <button
                      type="button"
                      onClick={() => onNavigateHash("#/sitroom/domestic")}
                      className="text-amber-300 hover:underline"
                    >
                      Homeland
                    </button>
                    <button
                      type="button"
                      onClick={() => onNavigateHash("#/sitroom/map")}
                      className="text-slate-400 hover:text-rose-300 inline-flex items-center gap-0.5"
                    >
                      Map <ArrowUpRight className="h-3 w-3" />
                    </button>
                  </div>
                </div>
                {bc?.theater_deltas && bc.theater_deltas.length > 0 ? (
                  <div className="divide-y divide-slate-800/70 text-xs">
                    {bc.theater_deltas.map((td) => (
                      <div key={td.theater} className="py-1 flex items-center justify-between gap-2">
                        <span className="text-slate-200 capitalize truncate">
                          {td.theater.replace(/_/g, " ")}
                          <span className="ml-1.5 text-[10px] text-slate-500">{td.high_crit_count} crit</span>
                        </span>
                        <span className="flex items-center gap-2 font-mono tabular-nums shrink-0">
                          <strong className="text-slate-100">{td.escalation_score}</strong>
                          <span
                            className={`text-[11px] font-semibold w-8 text-right ${
                              td.delta > 0 ? "text-rose-400" : td.delta < 0 ? "text-emerald-400" : "text-slate-500"
                            }`}
                          >
                            {td.delta > 0 ? `+${td.delta}` : td.delta}
                          </span>
                        </span>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="text-[11px] text-slate-500 italic">No cached theater metrics yet.</div>
                )}
              </div>
            </section>
            )}

            {/* What's News (Metis Nudges + Reminders & To-Dos) */}
            <section className={`${familyMode ? "" : "md:pl-6"} space-y-4`}>
              <div className="space-y-3">
                <div className="flex items-center justify-between gap-2 border-b border-slate-800 pb-1.5">
                  <div className="flex items-center gap-1.5 text-[10.5px] font-bold uppercase tracking-[0.16em] text-indigo-300">
                    <Bell className="h-3.5 w-3.5" />
                    <span>What&apos;s News · Metis</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <div className="inline-flex items-center rounded border border-slate-800 bg-slate-950/80 p-0.5 text-[9.5px] font-semibold">
                      {(["all", "alerts", "sparks"] as const).map((f) => (
                        <button
                          key={f}
                          type="button"
                          onClick={() => setNudgeFilter(f)}
                          className={`px-1.5 py-0.5 rounded capitalize transition ${
                            nudgeFilter === f
                              ? f === "sparks"
                                ? "bg-violet-500/25 text-violet-200"
                                : "bg-cyan-500/20 text-cyan-200"
                              : "text-slate-400 hover:text-slate-200"
                          }`}
                        >
                          {f}
                        </button>
                      ))}
                    </div>
                    <button
                      type="button"
                      onClick={() => onNavigateHash("#/system")}
                      className="text-[11px] text-slate-400 hover:text-indigo-300 inline-flex items-center gap-0.5"
                    >
                      System <ArrowUpRight className="h-3 w-3" />
                    </button>
                  </div>
                </div>

                {suite?.nudges && suite.nudges.length > 0 ? (
                  <ul className="divide-y divide-slate-800/80 text-xs">
                    {suite.nudges
                      .filter((n) => {
                        const isSp = String(n.category || "").startsWith("spark_");
                        if (nudgeFilter === "sparks") return isSp;
                        if (nudgeFilter === "alerts") return !isSp;
                        return true;
                      })
                      .map((n) => {
                        const isSp = String(n.category || "").startsWith("spark_");
                        const curRating = sparkRatings[n.id];
                        return (
                          <li key={n.id} className="py-2 first:pt-0">
                            <div className="flex items-start justify-between gap-2">
                              <button
                                type="button"
                                onClick={() => n.action_hash && onNavigateHash(n.action_hash)}
                                className="flex-1 min-w-0 text-left group"
                              >
                                <div className="flex items-center justify-between gap-2">
                                  <span className="font-semibold text-slate-100 group-hover:text-amber-200 transition">
                                    {n.title}
                                  </span>
                                  <span className={`text-[9.5px] uppercase tracking-wider shrink-0 ${isSp ? "text-violet-300" : "text-indigo-300"}`}>
                                    {n.category.replace("spark_", "")}
                                  </span>
                                </div>
                                {n.body && <p className="mt-0.5 text-[11px] text-slate-400 line-clamp-2">{n.body}</p>}
                              </button>
                              {isSp && (
                                <div className="flex items-center gap-1 shrink-0 pt-0.5">
                                  <button
                                    type="button"
                                    onClick={() => {
                                      setSparkRatings((p) => ({ ...p, [n.id]: 1 }));
                                      void metisApi.rateNudge(n.id, 1).catch(() => undefined);
                                    }}
                                    className={`p-0.5 rounded ${curRating === 1 ? "text-emerald-300 bg-emerald-500/20" : "text-slate-500 hover:text-emerald-300"}`}
                                  >
                                    <ThumbsUp className="w-3 h-3" />
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => {
                                      setSparkRatings((p) => ({ ...p, [n.id]: -1 }));
                                      void metisApi.rateNudge(n.id, -1).catch(() => undefined);
                                    }}
                                    className={`p-0.5 rounded ${curRating === -1 ? "text-rose-300 bg-rose-500/20" : "text-slate-500 hover:text-rose-300"}`}
                                  >
                                    <ThumbsDown className="w-3 h-3" />
                                  </button>
                                </div>
                              )}
                            </div>
                          </li>
                        );
                      })}
                  </ul>
                ) : (
                  <div className="text-xs text-slate-400 leading-relaxed">
                    No unread Metis dispatches at this hour. Background daemons are monitoring feeds on schedule.
                  </div>
                )}
              </div>

              <div className="border-t border-slate-800/80 pt-3 space-y-2">
                <div className="flex items-center justify-between text-[10.5px] font-bold uppercase tracking-[0.14em] text-cyan-300">
                  <span className="inline-flex items-center gap-1.5">
                    <ListTodo className="h-3.5 w-3.5" />
                    <span>Today&apos;s Focus &amp; Tasks</span>
                  </span>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[10px] normal-case tracking-normal text-slate-300">
                      {(suite?.tasks?.overdue_count ?? 0) > 0 && (
                        <span className="text-rose-300 font-semibold mr-2">
                          {suite?.tasks?.overdue_count} overdue
                        </span>
                      )}
                      {(suite?.tasks?.due_today_count ?? 0) > 0 && (
                        <span className="text-amber-300 font-semibold mr-2">
                          {suite?.tasks?.due_today_count} today
                        </span>
                      )}
                      <span>{suite?.tasks?.open_count ?? 0} open</span>
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        window.dispatchEvent(
                          new CustomEvent("metis:open-drawer", { detail: { tab: "tasks" } })
                        )
                      }
                      className="text-[10px] font-semibold normal-case tracking-normal text-cyan-300 hover:underline"
                    >
                      Tasks →
                    </button>
                  </div>
                </div>
                {(suite?.tasks?.open_count ?? 0) > 0 ? (
                  <ul className="space-y-1.5 text-xs">
                    {(
                      (suite?.tasks?.top_three_items && suite.tasks.top_three_items.length > 0
                        ? suite.tasks.top_three_items
                        : [
                            ...(suite?.tasks?.overdue_items || []),
                            ...(suite?.tasks?.due_today_items || []),
                            ...(suite?.tasks?.todos || []),
                          ]
                      ).slice(0, 4)
                    ).map((t) => (
                      <li key={t.id} className="flex items-center justify-between gap-2 text-[11px]">
                        <div className="flex items-center gap-1.5 min-w-0 flex-1">
                          <button
                            type="button"
                            onClick={() => void handleCompleteFrontPageTask(t.id)}
                            title="Mark complete"
                            className="w-3.5 h-3.5 rounded border border-slate-600 hover:border-emerald-400 hover:bg-emerald-500/20 flex items-center justify-center shrink-0 text-transparent hover:text-emerald-300 transition"
                          >
                            <Check className="w-2.5 h-2.5" />
                          </button>
                          {"pinned_today" in t && t.pinned_today && (
                            <Star className="w-3 h-3 fill-amber-400 text-amber-400 shrink-0" />
                          )}
                          {"priority" in t && t.priority === 1 && (
                            <span className="px-1 rounded border border-rose-500/45 bg-rose-500/15 text-rose-200 text-[9px] font-bold shrink-0">
                              P1
                            </span>
                          )}
                          <button
                            type="button"
                            onClick={() =>
                              window.dispatchEvent(
                                new CustomEvent("metis:open-drawer", { detail: { tab: "tasks" } })
                              )
                            }
                            className="truncate text-left text-slate-200 hover:text-cyan-200 transition"
                          >
                            {t.title}
                          </button>
                          {"app_tag" in t && t.app_tag && (
                            <span className="text-[9.5px] text-slate-500 shrink-0">#{t.app_tag}</span>
                          )}
                        </div>
                        {"is_overdue" in t && t.is_overdue ? (
                          <span className="text-[10px] text-rose-300 font-semibold shrink-0">Overdue</span>
                        ) : t.due_at ? (
                          <span className="text-[10px] text-amber-300 shrink-0">Due Today</span>
                        ) : (
                          <span className="text-[10px] text-slate-500 shrink-0">To-Do</span>
                        )}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-[11px] text-slate-500 italic">No open tasks — add one below.</p>
                )}
                <form onSubmit={(e) => void handleCreateQuickTask(e)} className="flex items-center gap-1.5 pt-0.5 no-print">
                  <input
                    type="text"
                    value={quickTaskTitle}
                    onChange={(e) => setQuickTaskTitle(e.target.value)}
                    placeholder="+ Quick task..."
                    disabled={creatingTask}
                    className="flex-1 min-w-0 bg-[#0d1424] border border-slate-800 focus:border-cyan-500/50 px-2 py-1 text-[11px] text-slate-200 placeholder:text-slate-500 outline-none"
                  />
                  <button
                    type="submit"
                    disabled={creatingTask || !quickTaskTitle.trim()}
                    className="inline-flex items-center gap-1 border border-cyan-500/40 bg-cyan-950/30 hover:bg-cyan-900/40 px-2 py-1 text-[10.5px] font-semibold text-cyan-200 disabled:opacity-40 transition shrink-0"
                  >
                    <Plus className="h-3 w-3" />
                    <span>Add</span>
                  </button>
                </form>
              </div>
            </section>
          </div>
        </div>

        {/* RIGHT OPINION, MARKETS & LIFESTYLE RAIL (4 cols) */}
        <div className="lg:col-span-4 lg:pl-6 space-y-6">
          {/* Markets & Portfolio (Hairline Financial Ledger) */}
          {!familyMode && (
          <section className="space-y-3">
            <div className="flex items-center justify-between border-b border-slate-700 pb-1.5">
              <div className="flex items-center gap-1.5 text-[10.5px] font-bold uppercase tracking-[0.16em] text-cyan-300">
                <Activity className="h-3.5 w-3.5" />
                <span>Markets &amp; Alpha</span>
              </div>
              <button
                type="button"
                onClick={() => onNavigateHash("#/home")}
                className="text-[11px] font-medium text-slate-400 hover:text-cyan-300 inline-flex items-center gap-0.5"
              >
                Open <ArrowUpRight className="h-3 w-3" />
              </button>
            </div>

            {alpha?.locked ? (
              <div className="border-l-2 border-amber-500/50 pl-3 py-1 space-y-2">
                <div className="flex items-center gap-2 text-xs font-semibold text-amber-200">
                  <Lock className="h-3.5 w-3.5 text-amber-400 shrink-0" />
                  <span>Alpha Balances Redacted</span>
                </div>
                <p className="text-[11.5px] leading-relaxed text-slate-400">
                  Enter your PIN to reveal portfolio net worth, daily P&amp;L, holdings movers, and pre-buy zone triggers.
                </p>
                <button
                  type="button"
                  onClick={() => onNavigateHash("#/home")}
                  className="border border-amber-500/50 bg-amber-500/15 px-3 py-1 text-xs font-bold text-amber-200 hover:bg-amber-500/25 transition"
                >
                  Unlock Alpha →
                </button>
              </div>
            ) : (
              <div className="space-y-3">
                <div className="divide-y divide-slate-800/80 border-b border-slate-800/80 text-xs">
                  <div className="pb-2 flex items-baseline justify-between">
                    <span className="text-[10px] uppercase tracking-wider text-slate-400">Net Value</span>
                    <span className="font-mono text-lg font-bold text-white tabular-nums">
                      {fmtMoney(alpha?.portfolio?.total_value)}
                    </span>
                  </div>
                  <div className="py-1.5 flex items-baseline justify-between">
                    <span className="text-slate-400">Day P&amp;L</span>
                    <span
                      className={`font-mono font-bold tabular-nums ${
                        (alpha?.portfolio?.day_pnl ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      {(alpha?.portfolio?.day_pnl ?? 0) >= 0 ? "+" : ""}
                      {fmtMoney(alpha?.portfolio?.day_pnl)}
                      {alpha?.portfolio?.day_pnl_pct != null
                        ? ` (${fmtPct(alpha.portfolio.day_pnl_pct)})`
                        : ""}
                    </span>
                  </div>
                  <div className="py-1.5 flex items-baseline justify-between text-[11px] text-slate-400">
                    <span>Cash ({alpha?.portfolio?.holding_count ?? 0} pos)</span>
                    <span className="font-mono text-slate-200 tabular-nums">
                      {fmtMoney(alpha?.portfolio?.cash)}
                    </span>
                  </div>
                </div>

                {(alpha?.playbook || alpha?.macro) && (
                  <div className="border border-slate-800/90 bg-[#0d1424]/70 px-2.5 py-2 space-y-1.5 text-[10.5px]">
                    {alpha?.playbook && (
                      <div className="flex flex-wrap items-center justify-between gap-1.5">
                        <button
                          type="button"
                          onClick={() => onNavigateHash("#/portfolio")}
                          className={`font-mono font-semibold px-1.5 py-0.5 border transition ${
                            alpha.playbook.holdings_cap_status === "over"
                              ? "border-rose-500/45 bg-rose-950/35 text-rose-200"
                              : alpha.playbook.holdings_cap_status === "at"
                              ? "border-amber-500/45 bg-amber-950/30 text-amber-200"
                              : "border-emerald-500/35 bg-emerald-950/25 text-emerald-200"
                          }`}
                          title="Holdings vs Playbook Max Cap"
                        >
                          {alpha.playbook.holdings_count}/{alpha.playbook.max_holdings} cap
                        </button>
                        <span className="font-mono text-slate-300">
                          Deployable{" "}
                          <strong className="text-slate-100">
                            {fmtMoney(alpha.playbook.deployable_cash_usd)}
                          </strong>
                        </span>
                        <button
                          type="button"
                          onClick={() => onNavigateHash("#/portfolio")}
                          title={
                            alpha.playbook.breaches.length > 0
                              ? alpha.playbook.breaches.join(" · ")
                              : "All Investor Playbook guardrails clean"
                          }
                          className={`px-1.5 py-0.5 border font-semibold transition ${
                            alpha.playbook.breach_count > 0
                              ? "border-rose-500/45 bg-rose-950/35 text-rose-200 hover:bg-rose-900/40"
                              : "border-emerald-500/35 bg-emerald-950/20 text-emerald-300"
                          }`}
                        >
                          {alpha.playbook.breach_count > 0
                            ? `${alpha.playbook.breach_count} Breach${alpha.playbook.breach_count > 1 ? "es" : ""}`
                            : "Playbook OK"}
                        </button>
                      </div>
                    )}
                    {alpha?.macro?.regime_label && (
                      <button
                        type="button"
                        onClick={() => onNavigateHash("#/macro")}
                        className="w-full flex items-center justify-between gap-2 pt-1 border-t border-slate-800/70 text-left hover:text-cyan-200 transition"
                      >
                        <span className="text-slate-400 truncate">
                          Macro:{" "}
                          <strong className="text-cyan-300 font-semibold">{alpha.macro.regime_label}</strong>
                        </span>
                        {alpha.macro.tailwind_weight_pct != null && alpha.macro.headwind_weight_pct != null && (
                          <span className="font-mono text-[10px] shrink-0">
                            <span className="text-emerald-400">+{Math.round(alpha.macro.tailwind_weight_pct)}% tw</span>
                            <span className="text-slate-600 mx-1">/</span>
                            <span className="text-rose-400">{Math.round(alpha.macro.headwind_weight_pct)}% hw</span>
                          </span>
                        )}
                      </button>
                    )}
                  </div>
                )}

                {alpha?.portfolio?.top_movers && alpha.portfolio.top_movers.length > 0 && (
                  <div>
                    <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500 mb-1">
                      Top Portfolio Movers
                    </div>
                    <div className="divide-y divide-slate-800/80 border-t border-b border-slate-800/80 text-xs font-mono tabular-nums">
                      {alpha.portfolio.top_movers.map((mv) => {
                        const pos = (mv.change_pct ?? 0) >= 0;
                        return (
                          <button
                            key={mv.symbol}
                            type="button"
                            onClick={() => onNavigateHash(`#/stock/${mv.symbol}`)}
                            className="w-full py-1.5 px-1 flex items-center justify-between hover:bg-slate-800/50 transition text-left"
                          >
                            <span className="font-bold text-slate-100">{mv.symbol}</span>
                            <span className="text-slate-400">{fmtPrice(mv.price)}</span>
                            <span className={pos ? "text-emerald-400 font-semibold" : "text-rose-400 font-semibold"}>
                              {fmtPct(mv.change_pct)}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}

                {alpha?.prebuy?.in_buy_zone && alpha.prebuy.in_buy_zone.length > 0 && (
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between">
                      <span className="text-[10px] font-bold uppercase tracking-wider text-emerald-400">
                        Antechamber Strike Zone ({alpha.prebuy.in_buy_zone_count})
                      </span>
                      <button
                        type="button"
                        onClick={() => onNavigateHash("#/prebuy")}
                        className="text-[10px] text-slate-400 hover:text-emerald-300"
                      >
                        Queue →
                      </button>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {alpha.prebuy.in_buy_zone.map((pb) => {
                        const swapHash = pb.planned_amount
                          ? `#/portfolio?swap_buy=${pb.symbol}&swap_amt=${Math.round(pb.planned_amount)}`
                          : `#/portfolio?swap_buy=${pb.symbol}`;
                        return (
                          <div
                            key={pb.symbol}
                            className="inline-flex items-center border border-emerald-500/40 bg-emerald-500/10 text-[11px] font-mono"
                          >
                            <button
                              type="button"
                              onClick={() => onNavigateHash(`#/stock/${pb.symbol}`)}
                              className="px-2 py-0.5 font-semibold text-emerald-200 hover:bg-emerald-500/20 transition"
                            >
                              {pb.symbol} @ {fmtPrice(pb.current_price)}
                            </button>
                            <button
                              type="button"
                              onClick={() => onNavigateHash(swapHash)}
                              title={`Launch Swap Simulator for ${pb.symbol}`}
                              className="border-l border-emerald-500/35 px-1.5 py-0.5 text-[10px] font-sans font-semibold text-cyan-200 hover:bg-cyan-500/20 transition"
                            >
                              Swap
                            </button>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>
            )}
          </section>
          )}

          {/* The Parlor · NYT Games-Style Daily Diversions */}
          <section className={`space-y-2.5 ${familyMode ? "" : "pt-4 border-t border-slate-800"}`}>
            <div className="flex items-center justify-between border-b border-slate-700 pb-1.5">
              <div className="flex items-center gap-1.5 text-[10.5px] font-bold uppercase tracking-[0.16em] text-emerald-300">
                <Gamepad2 className="h-3.5 w-3.5" />
                <span>Parlor · Daily Games</span>
              </div>
              <button
                type="button"
                onClick={() => onNavigateHash("#/games/lobby")}
                className="text-[11px] text-slate-400 hover:text-emerald-300 inline-flex items-center gap-0.5"
              >
                Lobby <ArrowUpRight className="h-3 w-3" />
              </button>
            </div>

            <div className="flex items-center justify-between text-[11px] font-mono">
              <span className="text-slate-300">
                Streak:{" "}
                <strong className={(games?.daily_streak ?? 0) > 0 ? "text-amber-300" : "text-slate-400"}>
                  {games?.daily_streak ?? 0}d
                </strong>
              </span>
              <span className="text-slate-400">
                Solved today:{" "}
                <strong className="text-emerald-300">{games?.played_today.length ?? 0}/6</strong>
              </span>
            </div>

            <div className="grid grid-cols-2 gap-1.5">
              {(games?.daily_puzzles || []).map((pz) => (
                <button
                  key={pz.id}
                  type="button"
                  onClick={() => onNavigateHash(pz.hash)}
                  className={`px-2.5 py-1.5 border text-left flex items-center justify-between gap-1.5 text-xs transition ${
                    pz.played_today
                      ? "border-emerald-500/40 bg-emerald-950/25 text-emerald-200"
                      : "border-slate-800 bg-[#0d1424]/70 text-slate-200 hover:border-emerald-500/40 hover:text-white"
                  }`}
                >
                  <span className="font-semibold truncate">{pz.label}</span>
                  {pz.played_today ? (
                    <Check className="h-3.5 w-3.5 text-emerald-400 shrink-0" />
                  ) : (
                    <ArrowUpRight className="h-3 w-3 text-slate-500 shrink-0" />
                  )}
                </button>
              ))}
            </div>

            {games?.recent_game && (
              <div className="text-[10.5px] text-slate-500 flex items-center justify-between gap-2">
                <span className="truncate">
                  Last: <strong className="text-slate-300 capitalize">{games.recent_game.game_type}</strong> (
                  {games.recent_game.outcome})
                </span>
                <span className="font-mono shrink-0">{games.total_games} played</span>
              </div>
            )}
          </section>

          {/* Chef Tonight & Pantry (NYT Cooking Column) */}
          <section className="space-y-2.5 pt-4 border-t border-slate-800">
            <div className="flex items-center justify-between border-b border-slate-700 pb-1.5">
              <div className="flex items-center gap-1.5 text-[10.5px] font-bold uppercase tracking-[0.16em] text-emerald-300">
                <ChefHat className="h-3.5 w-3.5" />
                <span>Tonight&apos;s Table</span>
              </div>
              <div className="flex items-center gap-2 text-[11px]">
                <button
                  type="button"
                  onClick={() => onNavigateHash("#/chef/plan")}
                  className="text-orange-300 hover:underline"
                >
                  Hopper
                </button>
                <button
                  type="button"
                  onClick={() => onNavigateHash("#/chef/groceries?view=pantry")}
                  className="text-cyan-300 hover:underline"
                >
                  Pantry
                </button>
                <button
                  type="button"
                  onClick={() => onNavigateHash("#/chef/tonight")}
                  className="text-slate-400 hover:text-emerald-300 inline-flex items-center gap-0.5"
                >
                  Dinner <ArrowUpRight className="h-3 w-3" />
                </button>
              </div>
            </div>

            {chef?.today_meals && chef.today_meals.length > 0 && (
              <div className="space-y-1.5">
                {chef.today_meals.map((m) => (
                  <div
                    key={m.id}
                    className="border border-emerald-500/30 bg-emerald-950/20 px-3 py-2 space-y-1"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-white min-w-0">
                        <Utensils className="h-3.5 w-3.5 text-emerald-400 shrink-0" />
                        <span className="truncate">{m.title}</span>
                      </span>
                      <span className="text-[9.5px] uppercase text-emerald-300">{m.meal_slot}</span>
                    </div>
                    {m.prep_reminder_text && (
                      <div className="text-[11px] text-amber-200 inline-flex items-center gap-1">
                        <Clock className="h-3 w-3 shrink-0" />
                        <span>
                          {m.prep_reminder_time ? `${m.prep_reminder_time} · ` : ""}
                          {m.prep_reminder_text}
                        </span>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}

            {chef?.hopper_active && chef.hopper_active.length > 0 ? (
              <div className="border border-slate-800/90 bg-[#0d1424]/80 p-2.5 space-y-1.5">
                <div className="flex items-center justify-between gap-2 text-[10.5px]">
                  <span className="font-bold uppercase tracking-wider text-orange-300">
                    Dinner Hopper ({chef.hopper_count ?? chef.hopper_active.length})
                  </span>
                  <div className="flex items-center gap-2">
                    {(chef.hopper_unsynced_count ?? 0) > 0 && (
                      <button
                        type="button"
                        onClick={() => onNavigateHash("#/chef/plan")}
                        className="text-amber-300 hover:underline font-medium"
                      >
                        {chef.hopper_unsynced_count} unsynced
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => onNavigateHash("#/chef/tonight")}
                      className="text-emerald-300 font-semibold hover:underline"
                    >
                      Pick One →
                    </button>
                  </div>
                </div>
                <div className="divide-y divide-slate-800/70">
                  {chef.hopper_active.slice(0, 4).map((h) => (
                    <button
                      key={h.id}
                      type="button"
                      onClick={() =>
                        onNavigateHash(h.recipe_id ? `#/chef/cook/${h.recipe_id}` : "#/chef/plan")
                      }
                      className="w-full py-1.5 text-left flex items-center justify-between gap-2 hover:text-orange-200 transition text-xs"
                    >
                      <span className="inline-flex items-center gap-1.5 min-w-0">
                        {h.use_first && (
                          <span className="px-1 py-0.2 rounded bg-amber-500/20 border border-amber-500/40 text-[9px] font-bold uppercase text-amber-200 shrink-0">
                            Use 1st
                          </span>
                        )}
                        <span className="truncate text-slate-200">{h.title}</span>
                      </span>
                      <span className="text-[10px] font-mono text-slate-400 shrink-0">
                        {h.total_minutes ? `${h.total_minutes}m` : `${h.servings} srv`}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              (!chef?.today_meals || chef.today_meals.length === 0) && (
                <div className="border border-slate-800 bg-[#0d1424] px-3 py-2 text-xs text-slate-400 flex items-center justify-between gap-2">
                  <span>No dinner scheduled.</span>
                  <button
                    type="button"
                    onClick={() => onNavigateHash("#/chef/tonight")}
                    className="text-emerald-300 font-semibold hover:underline shrink-0"
                  >
                    Pick Meal →
                  </button>
                </div>
              )
            )}

            {chef?.expiring_pantry && chef.expiring_pantry.length > 0 && (
              <div className="border border-amber-500/35 bg-amber-950/20 p-2.5 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-bold text-amber-200">
                    Use Soon ({chef.expiring_pantry.length} ≤3d)
                  </span>
                  <button
                    type="button"
                    onClick={() => onNavigateHash("#/chef/tonight?use_expiring=1")}
                    className="text-[10.5px] font-bold text-amber-300 hover:underline"
                  >
                    Match →
                  </button>
                </div>
                <div className="flex flex-wrap gap-1">
                  {chef.expiring_pantry.map((it) => (
                    <span
                      key={it.id}
                      className={`border px-1.5 py-0.5 text-[10.5px] ${
                        it.expiry_status === "expired"
                          ? "border-rose-500/40 bg-rose-500/15 text-rose-200"
                          : "border-amber-500/35 bg-amber-500/10 text-amber-100"
                      }`}
                    >
                      {it.name} ({it.days_until_expiry === 0 ? "today" : `${it.days_until_expiry}d`})
                    </span>
                  ))}
                </div>
              </div>
            )}

            <div className="text-[11px] text-slate-500 flex items-center justify-between font-mono">
              <span>Stocked: {chef?.pantry_count ?? 0}</span>
              <span>Groceries needed: {chef?.unchecked_groceries_count ?? 0}</span>
            </div>
          </section>

          {data &&
            OPTIONAL_APP_PLUGINS.map((plugin) => {
              const Section = plugin.BriefingSection;
              return Section ? (
                <Section
                  key={plugin.id}
                  data={data}
                  onNavigateHash={onNavigateHash}
                  fmtMoney={fmtMoney}
                />
              ) : null;
            })}

          {/* WatchRoom Sports & Screen */}
          <section className="space-y-2.5 pt-4 border-t border-slate-800">
            <div className="flex items-center justify-between border-b border-slate-700 pb-1.5">
              <div className="flex items-center gap-1.5 text-[10.5px] font-bold uppercase tracking-[0.16em] text-violet-300">
                <Tv className="h-3.5 w-3.5" />
                <span>Sports &amp; Screen</span>
              </div>
              <div className="flex items-center gap-2 text-[11px]">
                {!wr?.slate_loaded && (wr?.favorite_teams_count ?? 0) > 0 && (
                  <button
                    type="button"
                    onClick={handleLoadLiveSports}
                    className="inline-flex items-center gap-1 text-violet-300 hover:underline font-medium"
                  >
                    <Trophy className="h-3 w-3" /> Live Slate
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => onNavigateHash("#/watchroom/queue")}
                  className="text-slate-400 hover:text-violet-300 inline-flex items-center gap-0.5"
                >
                  Tube <ArrowUpRight className="h-3 w-3" />
                </button>
              </div>
            </div>

            {wr && (wr.live_games.length > 0 || wr.upcoming_games.length > 0) && (
              <div className="space-y-1 text-xs">
                {wr.live_games.map((g) => (
                  <div
                    key={g.id}
                    className="border border-emerald-500/30 bg-emerald-950/20 px-2.5 py-1.5 flex items-center justify-between gap-2"
                  >
                    <span className="font-semibold text-white truncate">LIVE · {g.name}</span>
                    <span className="text-emerald-300 font-mono text-[11px] shrink-0">{g.status_detail}</span>
                  </div>
                ))}
                {wr.upcoming_games.map((g) => (
                  <div
                    key={g.id}
                    className="border border-slate-800/90 bg-[#0d1424] px-2.5 py-1.5 flex items-center justify-between gap-2"
                  >
                    <span className="text-slate-200 truncate">{g.name}</span>
                    <span className="text-slate-400 text-[11px] shrink-0">
                      {g.status_detail}
                      {g.broadcasts.length ? ` · ${g.broadcasts[0]}` : ""}
                    </span>
                  </div>
                ))}
              </div>
            )}

            {wr?.queue_items && wr.queue_items.length > 0 ? (
              <div className="divide-y divide-slate-800/80 text-xs">
                {wr.queue_items.slice(0, 5).map((q) => (
                  <div key={q.id} className="py-1.5 flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 text-slate-200 min-w-0">
                      <Film className="h-3 w-3 text-violet-400 shrink-0" />
                      <span className="truncate">{q.title}</span>
                    </span>
                    <span className="text-[10px] uppercase text-slate-500 shrink-0">{q.status}</span>
                  </div>
                ))}
              </div>
            ) : (
              <div className="text-xs text-slate-400 italic">Queue is clear in WatchRoom.</div>
            )}
          </section>

          {/* Wayfinder Upcoming Trips & Bucket List */}
          {trips?.enabled &&
            ((trips.upcoming && trips.upcoming.length > 0) ||
              (trips.bucket_next && trips.bucket_next.length > 0)) && (
            <section className="space-y-2.5 pt-4 border-t border-slate-800">
              <div className="flex items-center justify-between border-b border-slate-700 pb-1.5">
                <div className="flex items-center gap-1.5 text-[10.5px] font-bold uppercase tracking-[0.16em] text-sky-300">
                  <Plane className="h-3.5 w-3.5" />
                  <span>Wayfinder Dispatch</span>
                </div>
                <div className="flex items-center gap-2 text-[11px]">
                  {(trips.completed_count ?? 0) > 0 && (
                    <button
                      type="button"
                      onClick={() => onNavigateHash("#/trips/scrapbook")}
                      className="text-amber-300 hover:underline"
                    >
                      Scrapbook ({trips.completed_count})
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => onNavigateHash("#/trips/itinerary")}
                    className="text-slate-400 hover:text-sky-300 inline-flex items-center gap-0.5"
                  >
                    Trips <ArrowUpRight className="h-3 w-3" />
                  </button>
                </div>
              </div>

              {trips.upcoming && trips.upcoming.length > 0 && (
                <div className="space-y-1.5">
                  {trips.upcoming.map((t) => (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => onNavigateHash("#/trips/itinerary")}
                      className="w-full text-left border border-slate-800/90 bg-[#0d1424] hover:border-sky-500/40 px-3 py-2 flex items-center justify-between gap-2 transition"
                    >
                      <div className="min-w-0">
                        <div className="text-xs font-semibold text-white truncate">{t.name}</div>
                        <div className="text-[11px] text-slate-400 truncate">
                          {t.destination_city}
                          {t.destination_state ? `, ${t.destination_state}` : ""} · {t.start_date}
                        </div>
                      </div>
                      <span className="font-mono text-[11px] font-bold text-sky-300 shrink-0">
                        {t.days_until <= 0 ? "Now" : `In ${t.days_until}d`}
                      </span>
                    </button>
                  ))}
                </div>
              )}

              {trips.bucket_next && trips.bucket_next.length > 0 && (
                <div className="border border-slate-800/80 bg-[#0d1424]/70 p-2.5 space-y-1.5">
                  <div className="flex items-center justify-between text-[10.5px]">
                    <span className="font-bold uppercase tracking-wider text-sky-300/90">
                      Bucket List ({trips.bucket_count ?? trips.bucket_next.length})
                    </span>
                    <button
                      type="button"
                      onClick={() => onNavigateHash("#/trips/discover?tab=bucket")}
                      className="text-sky-300 font-semibold hover:underline"
                    >
                      Ideas →
                    </button>
                  </div>
                  <div className="divide-y divide-slate-800/60">
                    {trips.bucket_next.slice(0, 3).map((b) => (
                      <button
                        key={b.id}
                        type="button"
                        onClick={() => onNavigateHash("#/trips/discover?tab=bucket")}
                        className="w-full py-1 text-left flex items-center justify-between gap-2 text-xs hover:text-sky-200 transition"
                      >
                        <span className="truncate text-slate-200">
                          {b.priority === "next" && (
                            <span className="mr-1.5 text-[9.5px] font-bold uppercase text-amber-300">
                              ★ Next
                            </span>
                          )}
                          {b.title || `${b.destination_city}, ${b.destination_state}`}
                        </span>
                        <span className="text-[10px] font-mono text-slate-400 shrink-0">
                          {b.target_season ? `${b.target_season} · ` : ""}
                          {b.est_days}d
                        </span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </section>
          )}
        </div>
      </div>

      {/* Broadsheet Colophon Footer */}
      <footer className="pt-2 flex flex-wrap items-center justify-between gap-3 text-[11px] font-mono text-slate-400">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <span className="uppercase tracking-[0.14em] text-slate-500 font-sans font-semibold">
            Credenza Colophon
          </span>
          {data &&
            OPTIONAL_APP_PLUGINS.map((plugin) => {
              const metric = plugin.getBriefingTickerMetric?.(data);
              if (!metric) return null;
              return (
                <React.Fragment key={plugin.id}>
                  <span className="text-slate-700">·</span>
                  <span>
                    {metric.label} <strong className="text-slate-200">{metric.value}</strong>
                  </span>
                </React.Fragment>
              );
            })}
          <span className="text-slate-700">·</span>
          <span>
            Pantry Exp{" "}
            <strong className={(chef?.expiring_soon_count ?? 0) > 0 ? "text-amber-300" : "text-slate-200"}>
              {chef?.expiring_soon_count ?? 0}
            </strong>
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-1.5">
            <Cpu className="h-3.5 w-3.5 text-slate-500" />
            <span>
              Engine: {suite?.jobs.enabled_jobs ?? 0}/{suite?.jobs.total_jobs ?? 0} active ·{" "}
              {suite?.jobs.running_jobs.length ?? 0} running
            </span>
          </span>
          <span
            className={`font-semibold ${
              (suite?.jobs.errored_jobs.length ?? 0) > 0 ? "text-rose-400" : "text-emerald-400"
            }`}
          >
            {suite?.jobs.errored_jobs.length ?? 0} err
          </span>
          <button
            type="button"
            onClick={() => onNavigateHash("#/system")}
            className="text-slate-300 hover:text-cyan-300 font-sans font-medium inline-flex items-center gap-0.5 no-print"
          >
            System Settings <ArrowUpRight className="h-3 w-3" />
          </button>
        </div>
      </footer>

      <GreatReadReaderModal
        article={activeReadArticle}
        onClose={() => setActiveReadArticle(null)}
        isSaved={
          activeReadArticle
            ? Boolean(activeReadArticle.saved || savedIdSet.has(activeReadArticle.id))
            : false
        }
        onToggleBookmark={(art) => void handleToggleGreatReadBookmark(art)}
        onMarkedRead={handleMarkedReadLocally}
      />
    </main>
  );
};
