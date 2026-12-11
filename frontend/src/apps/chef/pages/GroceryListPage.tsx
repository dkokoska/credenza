import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Check,
  Loader2,
  Plus,
  Send,
  ShoppingCart,
  Trash2,
} from "lucide-react";
import { chefApi } from "../api";
import type { GroceryItem } from "../types";
import { AISLE_ORDER, formatKitchenAmount } from "../utils";

export const GroceryListPage: React.FC = () => {
  const [items, setItems] = useState<GroceryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [newItemName, setNewItemName] = useState("");
  const [newAmount, setNewAmount] = useState("");
  const [newUnit, setNewUnit] = useState("");
  const [newAisle, setNewAisle] = useState("");
  const [sendingTg, setSendingTg] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadGroceries = useCallback(async () => {
    setLoading(true);
    try {
      const list = await chefApi.listGroceries();
      setItems(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load grocery list");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadGroceries();
  }, [loadGroceries]);

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newItemName.trim()) return;
    setError(null);
    try {
      await chefApi.addGroceryItem({
        item_name: newItemName.trim(),
        amount: newAmount ? Number(newAmount) : null,
        unit: newUnit.trim(),
        aisle: newAisle || undefined,
      });
      setNewItemName("");
      setNewAmount("");
      setNewUnit("");
      await loadGroceries();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add item");
    }
  };

  const handleToggle = async (item: GroceryItem) => {
    const nextChecked = !item.checked;
    setItems((prev) =>
      prev.map((x) => (x.id === item.id ? { ...x, checked: nextChecked } : x))
    );
    try {
      await chefApi.updateGroceryItem(item.id, { checked: nextChecked });
    } catch {
      await loadGroceries();
    }
  };

  const handleDelete = async (id: number) => {
    setItems((prev) => prev.filter((x) => x.id !== id));
    await chefApi.deleteGroceryItem(id);
  };

  const handleClearChecked = async () => {
    const res = await chefApi.clearCheckedGroceries();
    setItems(res.items);
    setNotice(`Cleared ${res.removed} checked item(s).`);
  };

  const handleSendTelegram = async () => {
    setSendingTg(true);
    setError(null);
    setNotice(null);
    try {
      await chefApi.sendGroceriesTelegram();
      setNotice("Sent aisle-grouped grocery list to your Telegram via Metis!");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Telegram send failed");
    } finally {
      setSendingTg(false);
    }
  };

  const unchecked = useMemo(() => items.filter((i) => !i.checked), [items]);
  const checked = useMemo(() => items.filter((i) => i.checked), [items]);

  const groupedUnchecked = useMemo(() => {
    const map: Record<string, GroceryItem[]> = {};
    for (const it of unchecked) {
      (map[it.aisle || "Other"] ||= []).push(it);
    }
    return map;
  }, [unchecked]);

  return (
    <div className="space-y-5 max-w-4xl mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-100 flex items-center gap-2.5">
            <ShoppingCart className="w-6 h-6 text-orange-400" />
            Grocery List
            <span className="px-2.5 py-0.5 rounded-full bg-orange-500/15 border border-orange-500/35 text-xs font-semibold text-orange-300">
              {unchecked.length} left
            </span>
          </h1>
          <p className="text-xs sm:text-sm text-slate-400 mt-0.5">
            Auto-merged by unit &amp; organized by supermarket aisle. Ready for the store in one tap.
          </p>
        </div>

        <div className="flex items-center gap-2">
          {checked.length > 0 && (
            <button
              type="button"
              onClick={handleClearChecked}
              className="px-3 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200 transition"
            >
              Clear Checked ({checked.length})
            </button>
          )}
          <button
            type="button"
            onClick={handleSendTelegram}
            disabled={sendingTg || unchecked.length === 0}
            className="px-4 py-2 rounded-xl bg-gradient-to-r from-cyan-500 to-sky-500 hover:from-cyan-400 hover:to-sky-400 text-slate-950 font-bold text-xs flex items-center gap-1.5 transition disabled:opacity-50"
          >
            {sendingTg ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
            Send to Telegram
          </button>
        </div>
      </div>

      {/* Quick Add Bar */}
      <form
        onSubmit={handleAdd}
        className="bg-[#0d1424] border border-slate-800 rounded-2xl p-3.5 grid grid-cols-1 sm:grid-cols-12 gap-2.5"
      >
        <input
          type="number"
          step="any"
          placeholder="Qty"
          value={newAmount}
          onChange={(e) => setNewAmount(e.target.value)}
          className="sm:col-span-2 px-3 py-2 rounded-xl bg-slate-900 border border-slate-800 text-sm text-slate-100"
        />
        <input
          type="text"
          placeholder="Unit (lb, bunch)"
          value={newUnit}
          onChange={(e) => setNewUnit(e.target.value)}
          className="sm:col-span-2 px-3 py-2 rounded-xl bg-slate-900 border border-slate-800 text-sm text-slate-100"
        />
        <input
          type="text"
          placeholder="Item (e.g. shallots, heavy cream, pappardelle)..."
          value={newItemName}
          onChange={(e) => setNewItemName(e.target.value)}
          className="sm:col-span-5 px-3 py-2 rounded-xl bg-slate-900 border border-slate-800 text-sm text-slate-100"
        />
        <select
          value={newAisle}
          onChange={(e) => setNewAisle(e.target.value)}
          className="sm:col-span-2 px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-200"
        >
          <option value="">Auto Aisle</option>
          {AISLE_ORDER.map((a) => (
            <option key={a} value={a}>
              {a}
            </option>
          ))}
        </select>
        <button
          type="submit"
          className="sm:col-span-1 py-2 rounded-xl bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-sm flex items-center justify-center"
        >
          <Plus className="w-4 h-4" />
        </button>
      </form>

      {notice && (
        <div className="px-3.5 py-2 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300">
          {notice}
        </div>
      )}
      {error && (
        <div className="px-3.5 py-2 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
          {error}
        </div>
      )}

      {loading ? (
        <div className="py-12 text-center text-sm text-slate-400">Loading grocery list...</div>
      ) : items.length === 0 ? (
        <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-8 text-center text-sm text-slate-400">
          Your grocery list is spotless. Add items above or push ingredients from your Meal Plan or Recipe Vault.
        </div>
      ) : (
        <div className="space-y-4">
          {AISLE_ORDER.map((aisle) => {
            const list = groupedUnchecked[aisle];
            if (!list || list.length === 0) return null;
            return (
              <div key={aisle} className="bg-[#0d1424] border border-slate-800 rounded-2xl overflow-hidden">
                <div className="px-4 py-2.5 bg-slate-900/80 border-b border-slate-800 flex items-center justify-between">
                  <span className="text-xs font-bold uppercase tracking-wider text-orange-300">{aisle}</span>
                  <span className="text-[11px] text-slate-500">{list.length}</span>
                </div>
                <div className="divide-y divide-slate-800/70">
                  {list.map((it) => {
                    const qty = formatKitchenAmount(it.amount);
                    return (
                      <div
                        key={it.id}
                        className="px-4 py-3 flex items-center justify-between gap-3 hover:bg-slate-900/40"
                      >
                        <button
                          type="button"
                          onClick={() => handleToggle(it)}
                          className="flex-1 flex items-center gap-3.5 text-left"
                        >
                          <span className="w-6 h-6 rounded-lg border-2 border-slate-600 hover:border-orange-400 flex items-center justify-center shrink-0 transition" />
                          <span className="text-sm sm:text-base text-slate-100">
                            {(qty || it.unit) && (
                              <span className="font-semibold text-orange-300 mr-1.5">
                                {[qty, it.unit].filter(Boolean).join(" ")}
                              </span>
                            )}
                            {it.item_name}
                          </span>
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDelete(it.id)}
                          className="p-1.5 text-slate-500 hover:text-rose-400"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    );
                  })}
                </div>
              </div>
            );
          })}

          {checked.length > 0 && (
            <div className="bg-[#0d1424]/70 border border-slate-800/70 rounded-2xl overflow-hidden">
              <div className="px-4 py-2 bg-slate-900/50 border-b border-slate-800/70 text-xs font-semibold text-slate-400">
                In Basket ({checked.length})
              </div>
              <div className="divide-y divide-slate-800/50">
                {checked.map((it) => (
                  <div key={it.id} className="px-4 py-2.5 flex items-center justify-between gap-3 opacity-60">
                    <button
                      type="button"
                      onClick={() => handleToggle(it)}
                      className="flex-1 flex items-center gap-3.5 text-left"
                    >
                      <span className="w-6 h-6 rounded-lg bg-emerald-500/20 border border-emerald-500/50 text-emerald-300 flex items-center justify-center shrink-0">
                        <Check className="w-4 h-4" />
                      </span>
                      <span className="text-sm line-through text-slate-400">
                        {[formatKitchenAmount(it.amount), it.unit, it.item_name].filter(Boolean).join(" ")}
                      </span>
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDelete(it.id)}
                      className="p-1 text-slate-500 hover:text-rose-400"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
