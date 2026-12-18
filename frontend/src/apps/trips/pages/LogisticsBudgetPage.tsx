import React, { useMemo, useRef, useState } from "react";
import {
  CheckSquare,
  DollarSign,
  FileUp,
  Luggage,
  Plus,
  Sparkles,
  Square,
  Trash2,
} from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { tripsApi } from "../api";
import type { BookingImportResponse, ParsedBookingItem, TripDetailResponse } from "../types";

interface Props {
  detail: TripDetailResponse | null;
  onRefresh: () => Promise<void>;
}

export const LogisticsBudgetPage: React.FC<Props> = ({ detail, onRefresh }) => {
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [rawText, setRawText] = useState("");
  const [importing, setImporting] = useState(false);
  const [importRes, setImportRes] = useState<BookingImportResponse | null>(null);
  const [importDay, setImportDay] = useState(1);

  const [expCat, setExpCat] = useState("dining");
  const [expLabel, setExpLabel] = useState("");
  const [expAmt, setExpAmt] = useState("");

  const [packCat, setPackCat] = useState("Essentials");
  const [packName, setPackName] = useState("");
  const [genPacking, setGenPacking] = useState(false);
  const [syncingCosts, setSyncingCosts] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const catTotals = useMemo(() => {
    const map: Record<string, number> = {};
    for (const ex of detail?.expenses ?? []) {
      const k = ex.category || "other";
      map[k] = (map[k] || 0) + ex.amount_usd;
    }
    return Object.entries(map).map(([cat, amount]) => ({
      category: cat.charAt(0).toUpperCase() + cat.slice(1),
      amount: Number(amount.toFixed(0)),
    }));
  }, [detail?.expenses]);

  const missingStopExpenses = useMemo(() => {
    if (!detail) return [];
    const existingLabels = new Set(
      detail.expenses.map((e) => e.label.trim().toLowerCase())
    );
    return detail.items.filter(
      (it) => it.cost_usd > 0 && !existingLabels.has(it.title.trim().toLowerCase())
    );
  }, [detail]);

  if (!detail) {
    return (
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-sm text-slate-400">
        Select or create a trip above to manage confirmations, budget, and packing.
      </div>
    );
  }

  const { trip, expenses, packing } = detail;
  const totalExp = expenses.reduce((s, e) => s + e.amount_usd, 0);
  const bookedTotal = expenses.filter((e) => e.is_booked).reduce((s, e) => s + e.amount_usd, 0);
  const plannedTotal = totalExp - bookedTotal;
  const remainingUsd = trip.budget_usd - totalExp;
  const bookedPct = trip.budget_usd > 0 ? Math.min(100, Math.round((bookedTotal / trip.budget_usd) * 100)) : 0;
  const plannedPct = trip.budget_usd > 0 ? Math.min(Math.max(0, 100 - bookedPct), Math.round((plannedTotal / trip.budget_usd) * 100)) : 0;
  const pctBudget = trip.budget_usd > 0 ? Math.min(100, Math.round((totalExp / trip.budget_usd) * 100)) : 0;
  const packedCount = packing.filter((p) => p.is_packed).length;

  const handleSyncStopCosts = async () => {
    if (!missingStopExpenses.length || syncingCosts) return;
    setSyncingCosts(true);
    setErr(null);
    setMsg(null);
    const catMap: Record<string, string> = {
      hotel: "lodging",
      sports: "tickets",
      event: "tickets",
      flight: "transport",
      museum: "attractions",
      attraction: "attractions",
      dining: "dining",
    };
    try {
      for (const it of missingStopExpenses) {
        await tripsApi.addExpense(trip.id, {
          category: catMap[it.category] || "other",
          label: it.title,
          amount_usd: it.cost_usd,
          is_booked: it.booking_status === "booked",
          notes: `Synced from Day ${it.day_number}`,
        });
      }
      setMsg(`Synced ${missingStopExpenses.length} itinerary stop cost(s) into the budget.`);
      await onRefresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not sync stop costs");
    } finally {
      setSyncingCosts(false);
    }
  };

  const handleImport = async () => {
    if (!file && !rawText.trim()) {
      setErr("Upload a booking PDF/screenshot or paste confirmation email text.");
      return;
    }
    setImporting(true);
    setErr(null);
    setMsg(null);
    try {
      const res = await tripsApi.importBooking({ file, rawText: rawText.trim() });
      setImportRes(res);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Booking import failed");
    } finally {
      setImporting(false);
    }
  };

  const handleCommitBooking = async (b: ParsedBookingItem) => {
    setErr(null);
    try {
      await tripsApi.addItem(trip.id, {
        day_number: importDay,
        category: b.category,
        title: b.title,
        start_time: b.start_time,
        end_time: b.end_time,
        venue_name: b.venue_name,
        address: b.address,
        cost_usd: b.cost_usd,
        booking_status: "booked",
        confirmation_code: b.confirmation_code,
        notes: b.notes,
      });
      if (b.cost_usd > 0) {
        await tripsApi.addExpense(trip.id, {
          category: b.category === "hotel" ? "lodging" : b.category === "sports" ? "tickets" : b.category,
          label: b.title,
          amount_usd: b.cost_usd,
          is_booked: true,
          notes: b.confirmation_code ? `Conf: ${b.confirmation_code}` : "",
        });
      }
      setMsg(`Added '${b.title}' to Day ${importDay}.`);
      await onRefresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not add parsed booking");
    }
  };

  const handleAddExpense = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!expLabel.trim()) return;
    try {
      await tripsApi.addExpense(trip.id, {
        category: expCat,
        label: expLabel.trim(),
        amount_usd: Number(expAmt) || 0,
      });
      setExpLabel("");
      setExpAmt("");
      await onRefresh();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Could not add expense");
    }
  };

  const handleAddPack = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!packName.trim()) return;
    try {
      await tripsApi.addPacking(trip.id, { category: packCat, item_name: packName.trim() });
      setPackName("");
      await onRefresh();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Could not add packing item");
    }
  };

  return (
    <div className="space-y-5">
      {err && <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">{err}</div>}
      {msg && <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/35 text-xs text-emerald-300">{msg}</div>}

      {/* 1. Gemini Multimodal Booking Importer */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
        <h3 className="text-sm font-bold text-slate-100 flex items-center gap-2">
          <FileUp className="w-4 h-4 text-sky-400" />
          Import Flight, Hotel &amp; Game Ticket Confirmations (Gemini AI)
        </h3>
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
          <div
            onClick={() => fileRef.current?.click()}
            className="lg:col-span-4 border-2 border-dashed border-slate-700 hover:border-sky-500/60 bg-slate-900/50 rounded-xl p-4 flex flex-col items-center justify-center text-center gap-1 cursor-pointer"
          >
            <input
              ref={fileRef}
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.webp"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              className="hidden"
            />
            <FileUp className="w-5 h-5 text-sky-400" />
            <div className="font-semibold text-slate-200">{file ? file.name : "Upload Confirmation PDF / Screenshot"}</div>
            <div className="text-[10px] text-slate-500">Airlines, hotels, Airbnb, MLB/Ticketmaster receipts</div>
          </div>
          <div className="lg:col-span-8 space-y-2">
            <textarea
              rows={3}
              value={rawText}
              onChange={(e) => setRawText(e.target.value)}
              placeholder="Or paste confirmation email text (flight times, hotel address, PNR confirmation code, ticket cost)..."
              className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="text-slate-400">Import to Day:</span>
                <select
                  value={importDay}
                  onChange={(e) => setImportDay(Number(e.target.value))}
                  className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100"
                >
                  {[1, 2, 3, 4, 5, 6, 7].map((d) => (
                    <option key={d} value={d}>
                      Day {d}
                    </option>
                  ))}
                </select>
              </div>
              <button
                type="button"
                disabled={importing}
                onClick={() => void handleImport()}
                className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold disabled:opacity-50"
              >
                <Sparkles className="w-3.5 h-3.5" />
                {importing ? "Extracting..." : "Extract Reservations"}
              </button>
            </div>
          </div>
        </div>

        {importRes && importRes.bookings.length > 0 && (
          <div className="pt-2 border-t border-slate-800 space-y-2">
            <div className="text-emerald-300 font-semibold">{importRes.summary}</div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
              {importRes.bookings.map((b, i) => (
                <div key={i} className="bg-slate-900/75 border border-slate-800 rounded-lg p-2.5 flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <div className="font-semibold text-slate-100">{b.title}</div>
                    <div className="text-[10.5px] text-slate-400">
                      {b.date} {b.start_time} · {b.venue_name} {b.confirmation_code ? `· Conf: ${b.confirmation_code}` : ""}
                      {b.cost_usd > 0 ? ` · $${b.cost_usd}` : ""}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => void handleCommitBooking(b)}
                    className="px-2.5 py-1 rounded bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-emerald-200 font-semibold shrink-0"
                  >
                    + Add Day {importDay}
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* 2. Budget & Packing Split */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-6 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-bold text-slate-100 flex items-center gap-1.5">
              <DollarSign className="w-4 h-4 text-emerald-400" />
              Trip Budget (${totalExp.toFixed(0)} / ${trip.budget_usd.toFixed(0)})
            </h3>
            <div className="flex items-center gap-2">
              {missingStopExpenses.length > 0 && (
                <button
                  type="button"
                  disabled={syncingCosts}
                  onClick={() => void handleSyncStopCosts()}
                  className="px-2.5 py-1 rounded-lg bg-sky-500/20 hover:bg-sky-500/30 border border-sky-500/45 text-sky-200 text-[11px] font-semibold disabled:opacity-50"
                >
                  {syncingCosts ? "Syncing..." : `Sync Stop Costs (+${missingStopExpenses.length})`}
                </button>
              )}
              <span className="text-cyan-300 font-semibold tabular-nums">{pctBudget}% allocated</span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-[11px]">
            <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-200 tabular-nums">
              Booked: ${bookedTotal.toFixed(0)}
            </span>
            <span className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-amber-200 tabular-nums">
              Planned: ${plannedTotal.toFixed(0)}
            </span>
            <span
              className={`px-2 py-0.5 rounded border tabular-nums ${
                remainingUsd >= 0
                  ? "bg-slate-900 border-slate-700 text-slate-200"
                  : "bg-rose-500/15 border-rose-500/35 text-rose-200"
              }`}
            >
              {remainingUsd >= 0
                ? `Remaining: $${remainingUsd.toFixed(0)}`
                : `Over Budget: $${Math.abs(remainingUsd).toFixed(0)}`}
            </span>
          </div>

          <div className="h-2 bg-slate-900 rounded-full overflow-hidden flex">
            <div className="h-full bg-emerald-500" style={{ width: `${bookedPct}%` }} title={`Booked: $${bookedTotal.toFixed(0)}`} />
            <div className="h-full bg-amber-400" style={{ width: `${plannedPct}%` }} title={`Planned: $${plannedTotal.toFixed(0)}`} />
          </div>

          {catTotals.length > 0 && (
            <div className="h-[150px]">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={catTotals}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="category" stroke="#94a3b8" fontSize={10} />
                  <YAxis stroke="#94a3b8" fontSize={10} />
                  <Tooltip contentStyle={{ backgroundColor: "#0b1120", borderColor: "#334155", fontSize: "11px" }} />
                  <Bar dataKey="amount" fill="#38bdf8" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}

          <form onSubmit={handleAddExpense} className="grid grid-cols-12 gap-1.5">
            <select
              value={expCat}
              onChange={(e) => setExpCat(e.target.value)}
              className="col-span-3 px-2 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100"
            >
              <option value="lodging">Lodging</option>
              <option value="tickets">Tickets</option>
              <option value="dining">Dining</option>
              <option value="transport">Transport</option>
              <option value="attractions">Attractions</option>
              <option value="other">Other</option>
            </select>
            <input
              type="text"
              value={expLabel}
              onChange={(e) => setExpLabel(e.target.value)}
              placeholder="Expense item"
              className="col-span-5 px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100"
            />
            <input
              type="number"
              min={0}
              value={expAmt}
              onChange={(e) => setExpAmt(e.target.value)}
              placeholder="$"
              className="col-span-2 px-2 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100"
            />
            <button type="submit" className="col-span-2 px-2 py-1.5 rounded bg-emerald-500 text-slate-950 font-semibold">
              Add
            </button>
          </form>

          <div className="space-y-1.5 max-h-[260px] overflow-y-auto">
            {expenses.map((ex) => (
              <div key={ex.id} className="flex items-center justify-between gap-2 bg-slate-900/60 border border-slate-800 rounded-lg px-2.5 py-1.5">
                <button
                  type="button"
                  onClick={() => void tripsApi.updateExpense(trip.id, ex.id, { is_booked: !ex.is_booked }).then(onRefresh)}
                  className="flex items-center gap-2 text-left min-w-0"
                >
                  {ex.is_booked ? (
                    <CheckSquare className="w-4 h-4 text-emerald-400 shrink-0" />
                  ) : (
                    <Square className="w-4 h-4 text-slate-500 shrink-0" />
                  )}
                  <span className="truncate text-slate-200">{ex.label}</span>
                  <span className="text-[10px] text-slate-500 uppercase">{ex.category}</span>
                </button>
                <div className="flex items-center gap-2 shrink-0">
                  <span className="font-mono font-semibold text-amber-300">${ex.amount_usd.toFixed(0)}</span>
                  <button
                    type="button"
                    onClick={() => void tripsApi.deleteExpense(trip.id, ex.id).then(onRefresh)}
                    className="text-slate-500 hover:text-rose-300"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Packing Checklist */}
        <div className="lg:col-span-6 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-bold text-slate-100 flex items-center gap-1.5">
              <Luggage className="w-4 h-4 text-violet-400" />
              Smart Packing List ({packedCount}/{packing.length})
            </h3>
            <button
              type="button"
              disabled={genPacking}
              onClick={async () => {
                setGenPacking(true);
                try {
                  await tripsApi.generatePacking(trip.id);
                  await onRefresh();
                } finally {
                  setGenPacking(false);
                }
              }}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-violet-500/20 hover:bg-violet-500/30 border border-violet-500/40 text-violet-200 font-semibold"
            >
              <Sparkles className="w-3.5 h-3.5" />
              {genPacking ? "Generating..." : "Weather + Event Auto-Pack"}
            </button>
          </div>

          <form onSubmit={handleAddPack} className="grid grid-cols-12 gap-1.5">
            <input
              type="text"
              value={packCat}
              onChange={(e) => setPackCat(e.target.value)}
              placeholder="Group"
              className="col-span-3 px-2 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100"
            />
            <input
              type="text"
              value={packName}
              onChange={(e) => setPackName(e.target.value)}
              placeholder="Add packing item..."
              className="col-span-7 px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100"
            />
            <button type="submit" className="col-span-2 inline-flex items-center justify-center px-2 py-1.5 rounded bg-violet-500 text-slate-950 font-semibold">
              <Plus className="w-3.5 h-3.5" />
            </button>
          </form>

          <div className="space-y-1.5 max-h-[380px] overflow-y-auto">
            {packing.map((pk) => (
              <div key={pk.id} className="flex items-center justify-between gap-2 bg-slate-900/60 border border-slate-800 rounded-lg px-2.5 py-1.5">
                <button
                  type="button"
                  onClick={() => void tripsApi.updatePacking(trip.id, pk.id, !pk.is_packed).then(onRefresh)}
                  className="flex items-center gap-2 text-left min-w-0"
                >
                  {pk.is_packed ? (
                    <CheckSquare className="w-4 h-4 text-emerald-400 shrink-0" />
                  ) : (
                    <Square className="w-4 h-4 text-slate-500 shrink-0" />
                  )}
                  <span className={pk.is_packed ? "line-through text-slate-500 truncate" : "text-slate-200 truncate"}>
                    {pk.item_name}
                  </span>
                  <span className="text-[10px] text-slate-500">{pk.category}</span>
                </button>
                <button
                  type="button"
                  onClick={() => void tripsApi.deletePacking(trip.id, pk.id).then(onRefresh)}
                  className="text-slate-500 hover:text-rose-300"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
