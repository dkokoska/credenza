import React, { useEffect, useMemo, useState } from "react";
import {
  BookOpen,
  Check,
  ChevronDown,
  ChevronRight,
  Cpu,
  EyeOff,
  Hammer,
  ListChecks,
  MapPin,
  Plus,
  Search,
  Sparkles,
  Trash2,
} from "lucide-react";
import { sidequestApi } from "../api";
import type {
  SidequestAskResponse,
  SidequestJournalItem,
  SidequestPinItem,
  SidequestQuestItem,
  SidequestRecipeItem,
} from "../types";

interface Props {
  gameId: string;
  gameName: string;
  worldName?: string;
  regions: string[];
  quests: SidequestQuestItem[];
  journal: SidequestJournalItem[];
  pins?: SidequestPinItem[];
  recipes?: SidequestRecipeItem[];
  initialQuestId?: string | null;
  onQuestUpdated: (q: SidequestQuestItem) => void;
  onQuestCreated: (q: SidequestQuestItem) => void;
  onJournalAdded: (entry: SidequestJournalItem) => void;
  onJournalDeleted: (id: number) => void;
  onJumpToPin?: (pinId: string) => void;
  onJumpToRecipe?: (recipeId: string) => void;
}

const STATUS_BADGE: Record<string, string> = {
  completed: "bg-emerald-500/15 border-emerald-500/40 text-emerald-300",
  active: "bg-amber-500/15 border-amber-500/40 text-amber-300",
  not_started: "bg-slate-800 border-slate-700 text-slate-400",
};

export const SidequestQuestsView: React.FC<Props> = ({
  gameId,
  gameName,
  worldName = "",
  regions,
  quests,
  journal,
  pins = [],
  recipes = [],
  initialQuestId,
  onQuestUpdated,
  onQuestCreated,
  onJournalAdded,
  onJournalDeleted,
  onJumpToPin,
  onJumpToRecipe,
}) => {
  const [questSearch, setQuestSearch] = useState("");
  const [typeFilter, setTypeFilter] = useState("all");
  const [regionFilter, setRegionFilter] = useState("All");
  const [statusFilter, setStatusFilter] = useState("all");
  const [expandedId, setExpandedId] = useState<string | null>(initialQuestId ?? quests[0]?.id ?? null);

  useEffect(() => {
    if (initialQuestId) {
      setExpandedId(initialQuestId);
    }
  }, [initialQuestId]);

  // Journal form
  const [jTitle, setJTitle] = useState("");
  const [jBody, setJBody] = useState("");
  const [jSaving, setJSaving] = useState(false);

  // Add quest modal
  const [showAddQ, setShowAddQ] = useState(false);
  const [qTitle, setQTitle] = useState("");
  const [qType, setQType] = useState("side");
  const [qGroup, setQGroup] = useState("Side Quest");
  const [qRegion, setQRegion] = useState(regions[0] ?? "");
  const [qStepsText, setQStepsText] = useState("");

  // Spoiler-Free AI Companion
  const [question, setQuestion] = useState("");
  const [spoilerFree, setSpoilerFree] = useState(true);
  const [asking, setAsking] = useState(false);
  const [askErr, setAskErr] = useState<string | null>(null);
  const [answer, setAnswer] = useState<SidequestAskResponse | null>(null);

  const recipesLongestFirst = useMemo(() => {
    return [...recipes]
      .filter((r) => r.name.trim().length >= 5)
      .sort((a, b) => b.name.length - a.name.length);
  }, [recipes]);

  const matchRecipeForStep = (stepText: string): SidequestRecipeItem | null => {
    const low = stepText.toLowerCase();
    for (const r of recipesLongestFirst) {
      const rn = r.name.toLowerCase().replace(/\s*\([^)]*\)$/, "").trim();
      if (rn.length >= 5 && low.includes(rn)) {
        return r;
      }
    }
    return null;
  };

  const findLinkedPin = (q: SidequestQuestItem): SidequestPinItem | null => {
    if (pins.length === 0) return null;
    const hay = `${q.title} ${q.region}`.toLowerCase();
    // 1. Direct Quest Location POI match by distinct words (>= 5 chars)
    const qWords = q.title
      .toLowerCase()
      .split(/[^a-z0-9]+/)
      .filter((w) => w.length >= 5 && !["quest", "liberation"].includes(w));
    if (qWords.length > 0) {
      const qPoi = pins.find(
        (p) =>
          p.group_name === "Quests & Events" &&
          qWords.some((w) => p.title.toLowerCase().includes(w))
      );
      if (qPoi) return qPoi;
    }
    // 2. Settlement / Landmark pin match
    const regLow = (q.region || "").trim().toLowerCase();
    const worldLow = worldName.trim().toLowerCase();
    const isSettlementCat = (cat: string) =>
      ["village", "settlement", "town", "city", "fast travel"].includes(cat.toLowerCase());
    if (regLow && regLow !== worldLow) {
      const vPin = pins.find(
        (p) =>
          isSettlementCat(p.category) &&
          (p.title.toLowerCase() === regLow || regLow.includes(p.title.toLowerCase()))
      );
      if (vPin) return vPin;
    }
    const titleVillage = pins.find(
      (p) => isSettlementCat(p.category) && hay.includes(p.title.toLowerCase())
    );
    if (titleVillage) return titleVillage;
    return null;
  };

  const matchPinByTitle = (name: string): SidequestPinItem | null => {
    const clean = name.trim().toLowerCase();
    if (!clean) return null;
    return (
      pins.find((p) => p.title.toLowerCase() === clean) ??
      pins.find((p) => p.title.toLowerCase().includes(clean) || p.category.toLowerCase() === clean) ??
      null
    );
  };

  const matchRecipeByTitle = (name: string): SidequestRecipeItem | null => {
    const clean = name.trim().toLowerCase();
    if (!clean) return null;
    return (
      recipes.find((r) => r.name.toLowerCase() === clean) ??
      recipes.find((r) => r.name.toLowerCase().includes(clean)) ??
      null
    );
  };

  const filteredQuests = useMemo(() => {
    const sq = questSearch.trim().toLowerCase();
    return quests.filter((q) => {
      if (typeFilter !== "all" && q.quest_type !== typeFilter) return false;
      if (regionFilter !== "All" && q.region !== regionFilter) return false;
      if (statusFilter !== "all" && q.status !== statusFilter) return false;
      if (
        sq &&
        !q.title.toLowerCase().includes(sq) &&
        !q.act_or_group.toLowerCase().includes(sq) &&
        !q.region.toLowerCase().includes(sq) &&
        !q.notes.toLowerCase().includes(sq) &&
        !q.steps.some((s) => s.text.toLowerCase().includes(sq))
      ) {
        return false;
      }
      return true;
    });
  }, [quests, questSearch, typeFilter, regionFilter, statusFilter]);

  const handleToggleStep = async (q: SidequestQuestItem, stepIdx: number) => {
    const nextSteps = q.steps.map((s, idx) =>
      idx === stepIdx ? { ...s, done: !s.done } : s
    );
    const updated = await sidequestApi.updateQuest(q.id, { steps: nextSteps });
    onQuestUpdated(updated);
  };

  const handleSetStatus = async (q: SidequestQuestItem, status: string) => {
    const updated = await sidequestApi.updateQuest(q.id, { status });
    onQuestUpdated(updated);
  };

  const handleAddJournal = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!jTitle.trim() || !jBody.trim()) return;
    setJSaving(true);
    try {
      const created = await sidequestApi.addJournal(gameId, {
        title: jTitle.trim(),
        body: jBody.trim(),
        tags: ["session"],
      });
      onJournalAdded(created);
      setJTitle("");
      setJBody("");
    } finally {
      setJSaving(false);
    }
  };

  const handleAsk = async (localOnly: boolean) => {
    if (!question.trim()) return;
    setAsking(true);
    setAskErr(null);
    try {
      const res = await sidequestApi.askCompanion(gameId, {
        question: question.trim(),
        spoiler_free: spoilerFree,
        local_only: localOnly,
      });
      setAnswer(res);
    } catch (err) {
      setAskErr(err instanceof Error ? err.message : "AI companion request failed");
    } finally {
      setAsking(false);
    }
  };

  const handleCreateQuest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!qTitle.trim()) return;
    const steps = qStepsText
      .split("\n")
      .map((s) => s.trim())
      .filter(Boolean)
      .map((text) => ({ text, done: false }));
    const created = await sidequestApi.createQuest(gameId, {
      title: qTitle.trim(),
      quest_type: qType,
      act_or_group: qGroup.trim() || "Side Quest",
      region: qRegion,
      steps,
    });
    onQuestCreated(created);
    setExpandedId(created.id);
    setShowAddQ(false);
    setQTitle("");
    setQStepsText("");
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
      {/* Left 7 cols: Quests */}
      <div className="lg:col-span-7 space-y-3">
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                { k: "all", label: "All Quests" },
                { k: "main", label: "Main Story" },
                { k: "side", label: "Side Quests" },
                { k: "shrine", label: "Shrines" },
              ] as const
            ).map((t) => (
              <button
                key={t.k}
                type="button"
                onClick={() => setTypeFilter(t.k)}
                className={`px-2.5 py-1 rounded-lg font-semibold ${
                  typeFilter === t.k ? "bg-amber-500/20 text-amber-300" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="w-3 h-3 text-slate-500 absolute left-2 top-1/2 -translate-y-1/2" />
              <input
                value={questSearch}
                onChange={(e) => setQuestSearch(e.target.value)}
                placeholder={`Search ${quests.length} quests...`}
                className="w-36 pl-6 pr-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-[11px] text-slate-100 focus:outline-none focus:border-amber-500"
              />
            </div>
            <select
              value={regionFilter}
              onChange={(e) => setRegionFilter(e.target.value)}
              className="px-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-[11px] text-slate-200"
            >
              <option value="All">All Regions</option>
              {regions.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="px-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-[11px] text-slate-200"
            >
              <option value="all">All Status</option>
              <option value="not_started">Not Started</option>
              <option value="active">Active</option>
              <option value="completed">Completed</option>
            </select>
            <button
              type="button"
              onClick={() => setShowAddQ(true)}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-amber-500/15 border border-amber-500/40 text-amber-200 font-semibold"
            >
              <Plus className="w-3.5 h-3.5" /> Quest
            </button>
          </div>
        </div>

        <div className="space-y-2">
          {filteredQuests.map((q) => {
            const isOpen = expandedId === q.id;
            const doneSteps = q.steps.filter((s) => s.done).length;
            return (
              <div key={q.id} className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
                <button
                  type="button"
                  onClick={() => setExpandedId(isOpen ? null : q.id)}
                  className="w-full px-4 py-3 flex items-center justify-between gap-3 text-left hover:bg-slate-800/35"
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    {isOpen ? (
                      <ChevronDown className="w-4 h-4 text-amber-400 shrink-0" />
                    ) : (
                      <ChevronRight className="w-4 h-4 text-slate-500 shrink-0" />
                    )}
                    <div className="min-w-0">
                      <div className="text-xs font-bold text-slate-100 truncate">{q.title}</div>
                      <div className="text-[11px] text-slate-400 truncate">
                        {q.act_or_group}
                        {q.region ? ` · ${q.region}` : ""}
                        {q.giver ? ` · ${q.giver}` : ""}
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0 text-[10px]">
                    {q.steps.length > 0 && (
                      <span className="text-slate-400 tabular-nums">
                        {doneSteps}/{q.steps.length}
                      </span>
                    )}
                    <span className={`px-2 py-0.5 rounded border font-semibold ${STATUS_BADGE[q.status] ?? STATUS_BADGE.not_started}`}>
                      {q.status.replace("_", " ")}
                    </span>
                  </div>
                </button>

                {isOpen && (
                  <div className="px-4 pb-3.5 pt-1 border-t border-slate-800/80 space-y-2.5 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
                      <div className="flex flex-wrap items-center gap-2">
                        {q.prereq && <span>Before: <strong className="text-slate-200">{q.prereq}</strong></span>}
                        {q.rewards && <span>Rewards: <strong className="text-emerald-300">{q.rewards}</strong></span>}
                        {(() => {
                          const linkedPin = findLinkedPin(q);
                          return linkedPin && onJumpToPin ? (
                            <button
                              type="button"
                              onClick={() => onJumpToPin(linkedPin.id)}
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-[10px] font-semibold text-amber-200"
                            >
                              <MapPin className="w-2.5 h-2.5" /> Map: {linkedPin.title}
                            </button>
                          ) : null;
                        })()}
                      </div>
                      <select
                        value={q.status}
                        onChange={(e) => void handleSetStatus(q, e.target.value)}
                        className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-[11px] text-slate-200"
                      >
                        <option value="not_started">Not Started</option>
                        <option value="active">Active</option>
                        <option value="completed">Completed</option>
                      </select>
                    </div>

                    {q.steps.length > 0 && (
                      <div className="space-y-1">
                        {q.steps.map((st, idx) => {
                          const stepRecipe = !st.done ? matchRecipeForStep(st.text) : null;
                          return (
                            <div
                              key={idx}
                              className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-slate-900/60 hover:bg-slate-900"
                            >
                              <button
                                type="button"
                                onClick={() => void handleToggleStep(q, idx)}
                                className="flex-1 flex items-center gap-2 text-left min-w-0"
                              >
                                <span
                                  className={`w-4 h-4 rounded border flex items-center justify-center shrink-0 ${
                                    st.done
                                      ? "bg-emerald-500 border-emerald-400 text-slate-950"
                                      : "border-slate-600"
                                  }`}
                                >
                                  {st.done && <Check className="w-3 h-3" />}
                                </span>
                                <span className={st.done ? "line-through text-slate-500" : "text-slate-200"}>
                                  {st.text}
                                </span>
                              </button>
                              {stepRecipe && onJumpToRecipe && (
                                <button
                                  type="button"
                                  onClick={() => onJumpToRecipe(stepRecipe.id)}
                                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-[10px] font-semibold text-emerald-200 shrink-0"
                                >
                                  <Hammer className="w-2.5 h-2.5" /> Craft: {stepRecipe.name}
                                </button>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
          {filteredQuests.length === 0 && (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-xs text-slate-500">
              No quests match these filters.
            </div>
          )}
        </div>
      </div>

      {/* Right 5 cols: Where I Left Off Journal + Spoiler-Free AI Companion */}
      <div className="lg:col-span-5 space-y-4">
        <section className="bg-[#0d1424] border border-amber-500/30 rounded-xl p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-amber-300">
              <Sparkles className="w-4 h-4" /> AI Companion ({gameName})
            </div>
            <button
              type="button"
              onClick={() => setSpoilerFree((v) => !v)}
              className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[10px] font-semibold ${
                spoilerFree
                  ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                  : "bg-rose-500/15 border-rose-500/40 text-rose-300"
              }`}
            >
              <EyeOff className="w-3 h-3" />
              {spoilerFree ? "Spoiler-Free Hints" : "Full Walkthrough"}
            </button>
          </div>

          <textarea
            rows={2}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder={`Ask about ${gameName} (e.g. Where do I find early Tin Ore safely?)`}
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 focus:outline-none focus:border-amber-500"
          />

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={asking || !question.trim()}
              onClick={() => void handleAsk(false)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/45 text-amber-200 text-xs font-semibold disabled:opacity-50"
            >
              <Sparkles className={`w-3.5 h-3.5 ${asking ? "animate-spin" : ""}`} />
              {asking ? "Thinking..." : "Ask Gemini"}
            </button>
            <button
              type="button"
              disabled={asking || !question.trim()}
              onClick={() => void handleAsk(true)}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-300 text-xs font-semibold disabled:opacity-50"
            >
              <Cpu className="w-3.5 h-3.5" /> Local LLM
            </button>
            {askErr && <span className="text-[11px] text-rose-400">{askErr}</span>}
          </div>

          {answer && (
            <div className="bg-slate-900/75 border border-slate-800 rounded-lg p-3 space-y-2 text-xs">
              <div className="flex items-center justify-between text-[10px] text-slate-400">
                <span>{answer.spoiler_free ? "Spoiler-Free Guidance" : "Full Walkthrough"}</span>
                <span>{answer.model_used}</span>
              </div>
              <p className="text-slate-200 leading-relaxed">{answer.answer}</p>
              {answer.hints.length > 0 && (
                <ul className="list-disc pl-4 space-y-1 text-[11px] text-slate-300">
                  {answer.hints.map((h, i) => (
                    <li key={i}>{h}</li>
                  ))}
                </ul>
              )}
              {(answer.related_pins.length > 0 || answer.related_recipes.length > 0) && (
                <div className="flex flex-wrap gap-1.5 pt-1 border-t border-slate-800/80">
                  {answer.related_pins.map((rp) => {
                    const hit = matchPinByTitle(rp);
                    return hit && onJumpToPin ? (
                      <button
                        key={`p-${rp}`}
                        type="button"
                        onClick={() => onJumpToPin(hit.id)}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-[10px] font-semibold text-amber-200"
                      >
                        <MapPin className="w-2.5 h-2.5" /> {hit.title}
                      </button>
                    ) : null;
                  })}
                  {answer.related_recipes.map((rr) => {
                    const hit = matchRecipeByTitle(rr);
                    return hit && onJumpToRecipe ? (
                      <button
                        key={`r-${rr}`}
                        type="button"
                        onClick={() => onJumpToRecipe(hit.id)}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-[10px] font-semibold text-emerald-200"
                      >
                        <Hammer className="w-2.5 h-2.5" /> {hit.name}
                      </button>
                    ) : null;
                  })}
                </div>
              )}
            </div>
          )}
        </section>

        {/* Where I Left Off Journal */}
        <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
          <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-200">
            <BookOpen className="w-4 h-4 text-amber-400" /> Where I Left Off Journal
          </div>

          <form onSubmit={handleAddJournal} className="space-y-2 text-xs">
            <input
              value={jTitle}
              onChange={(e) => setJTitle(e.target.value)}
              placeholder="Session title (e.g. Boss prep or base expansion)"
              className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-amber-500"
            />
            <textarea
              rows={2}
              value={jBody}
              onChange={(e) => setJBody(e.target.value)}
              placeholder="Where you stopped, what to craft/explore next session..."
              className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-amber-500"
            />
            <button
              type="submit"
              disabled={jSaving || !jTitle.trim() || !jBody.trim()}
              className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-semibold disabled:opacity-50"
            >
              {jSaving ? "Saving..." : "Save Session Bookmark"}
            </button>
          </form>

          <div className="space-y-2 max-h-80 overflow-y-auto">
            {journal.map((entry) => (
              <div key={entry.id} className="bg-slate-900/65 border border-slate-800 rounded-lg p-3 space-y-1 text-xs">
                <div className="flex items-start justify-between gap-2">
                  <div className="font-bold text-slate-100">{entry.title}</div>
                  <button
                    type="button"
                    onClick={async () => {
                      await sidequestApi.deleteJournal(entry.id);
                      onJournalDeleted(entry.id);
                    }}
                    className="text-slate-500 hover:text-rose-400"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
                <p className="text-[11px] text-slate-300 leading-relaxed">{entry.body}</p>
                <div className="text-[10px] text-slate-500">{new Date(entry.created_at).toLocaleString()}</div>
              </div>
            ))}
          </div>
        </section>
      </div>

      {showAddQ && (
        <div className="fixed inset-0 z-50 bg-slate-950/75 flex items-center justify-center p-4">
          <form
            onSubmit={handleCreateQuest}
            className="w-full max-w-md bg-[#0d1424] border border-slate-700 rounded-2xl p-5 space-y-3 text-xs"
          >
            <div className="text-sm font-bold text-slate-100 flex items-center gap-2">
              <ListChecks className="w-4 h-4 text-amber-400" /> Add Quest
            </div>
            <input
              required
              placeholder="Quest Title"
              value={qTitle}
              onChange={(e) => setQTitle(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            />
            <div className="grid grid-cols-3 gap-2">
              <select
                value={qType}
                onChange={(e) => setQType(e.target.value)}
                className="px-2 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              >
                <option value="main">Main Story</option>
                <option value="side">Side Quest</option>
                <option value="shrine">Shrine</option>
              </select>
              <input
                placeholder="Act / Village"
                value={qGroup}
                onChange={(e) => setQGroup(e.target.value)}
                className="px-2 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              />
              <input
                placeholder="Region"
                value={qRegion}
                onChange={(e) => setQRegion(e.target.value)}
                className="px-2 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              />
            </div>
            <textarea
              rows={3}
              placeholder="Steps (one per line)"
              value={qStepsText}
              onChange={(e) => setQStepsText(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowAddQ(false)}
                className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="px-3 py-1.5 rounded-lg bg-amber-500 text-slate-950 font-bold"
              >
                Save Quest
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
