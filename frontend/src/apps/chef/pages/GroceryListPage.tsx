import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Archive,
  Camera,
  Check,
  ChefHat,
  Clock,
  Loader2,
  PackageCheck,
  Plus,
  ScanBarcode,
  Send,
  ShoppingCart,
  Trash2,
} from "lucide-react";
import { getHashQueryParam, setHashQueryParam } from "../../../core/navigation";
import { chefApi } from "../api";
import { PantryBarcodeScannerModal } from "../components/PantryBarcodeScannerModal";
import type { GroceryItem, PantryItem } from "../types";
import { AISLE_ORDER, formatKitchenAmount } from "../utils";

interface Props {
  hash?: string;
  onNavigateHash?: (hash: string) => void;
}

const PANTRY_LOCATIONS = ["Fridge", "Freezer", "Pantry", "Spice Rack"];

function formatExpiryBadge(it: PantryItem): { text: string; cls: string } | null {
  if (!it.expires_on) return null;
  if (it.expiry_status === "expired") {
    return {
      text: `Expired (${Math.abs(it.days_until_expiry || 0)}d)`,
      cls: "bg-rose-500/20 border-rose-500/45 text-rose-200",
    };
  }
  if (it.expiry_status === "soon") {
    const d = it.days_until_expiry ?? 0;
    return {
      text: d === 0 ? "Expires today" : `${d}d left`,
      cls: "bg-amber-500/20 border-amber-500/45 text-amber-200",
    };
  }
  return {
    text: it.expires_on,
    cls: "bg-emerald-500/10 border-emerald-500/30 text-emerald-300",
  };
}

export const GroceryListPage: React.FC<Props> = ({ hash, onNavigateHash }) => {
  const urlView = useMemo(() => {
    const v = getHashQueryParam(hash ?? window.location.hash, "view");
    return v === "pantry" ? "pantry" : "groceries";
  }, [hash]);
  const [view, setView] = useState<"groceries" | "pantry">(urlView);

  useEffect(() => {
    setView(urlView);
  }, [urlView]);

  const switchView = (next: "groceries" | "pantry") => {
    setView(next);
    onNavigateHash?.(
      next === "groceries"
        ? "#/chef/groceries"
        : setHashQueryParam("#/chef/groceries", { view: "pantry" })
    );
  };

  // Shopping list state
  const [items, setItems] = useState<GroceryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [newItemName, setNewItemName] = useState("");
  const [newAmount, setNewAmount] = useState("");
  const [newUnit, setNewUnit] = useState("");
  const [newAisle, setNewAisle] = useState("");
  const [sendingTg, setSendingTg] = useState(false);
  const [movingPantry, setMovingPantry] = useState(false);

  // Pantry & Fridge state
  const [pantryItems, setPantryItems] = useState<PantryItem[]>([]);
  const [pantryLocFilter, setPantryLocFilter] = useState("all");
  const [pName, setPName] = useState("");
  const [pAmount, setPAmount] = useState("");
  const [pUnit, setPUnit] = useState("");
  const [pLocation, setPLocation] = useState("Fridge");
  const [pExpires, setPExpires] = useState("");
  const [scanningFridge, setScanningFridge] = useState(false);
  const [barcodeModalOpen, setBarcodeModalOpen] = useState(false);

  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [gList, pList] = await Promise.all([
        chefApi.listGroceries(),
        chefApi.listPantry().catch(() => []),
      ]);
      setItems(gList);
      setPantryItems(pList);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load grocery & pantry data");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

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
      await loadAll();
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
      await loadAll();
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

  const handleMoveToPantry = async () => {
    setMovingPantry(true);
    setError(null);
    setNotice(null);
    try {
      const res = await chefApi.moveCheckedGroceriesToPantry();
      setItems(res.grocery_items);
      setPantryItems(res.pantry_items);
      setNotice(
        `Stocked ${res.moved_count} checked item(s) into Fridge & Pantry with shelf-life tracking!`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed moving groceries to pantry");
    } finally {
      setMovingPantry(false);
    }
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

  const handleAddPantry = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pName.trim()) return;
    setError(null);
    try {
      await chefApi.addPantryItem({
        item_name: pName.trim(),
        amount: pAmount ? Number(pAmount) : null,
        unit: pUnit.trim(),
        location: pLocation,
        ...(pExpires.trim() ? { expires_on: pExpires.trim() } : {}),
      });
      setPName("");
      setPAmount("");
      setPUnit("");
      setPExpires("");
      const updated = await chefApi.listPantry();
      setPantryItems(updated);
      setNotice("Stocked item in Fridge & Pantry.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed adding pantry item");
    }
  };

  const handleSnapFridgePhoto = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setScanningFridge(true);
    setError(null);
    setNotice(null);
    try {
      const res = await chefApi.scanFridgeIngredients(file);
      const ings = res.ingredients || [];
      for (const ing of ings) {
        await chefApi.addPantryItem({ item_name: ing, location: "Fridge" });
      }
      const updated = await chefApi.listPantry();
      setPantryItems(updated);
      setNotice(`Scanned ${ings.length} ingredient(s) straight into your Fridge!`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed scanning fridge photo");
    } finally {
      setScanningFridge(false);
      e.target.value = "";
    }
  };

  const handleDeletePantry = async (id: number) => {
    setPantryItems((prev) => prev.filter((x) => x.id !== id));
    await chefApi.deletePantryItem(id);
  };

  const handleExtendExpiry = async (item: PantryItem, addDays: number) => {
    const base = item.expires_on ? new Date(`${item.expires_on}T00:00:00Z`) : new Date();
    base.setUTCDate(base.getUTCDate() + addDays);
    const nextYmd = base.toISOString().slice(0, 10);
    const updated = await chefApi.updatePantryItem(item.id, { expires_on: nextYmd });
    setPantryItems((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
  };

  const unchecked = useMemo(() => items.filter((i) => !i.checked), [items]);
  const checked = useMemo(() => items.filter((i) => i.checked), [items]);
  const expiringSoon = useMemo(
    () =>
      pantryItems.filter(
        (it) => it.expiry_status === "soon" || it.expiry_status === "expired"
      ),
    [pantryItems]
  );

  const groupedUnchecked = useMemo(() => {
    const map: Record<string, GroceryItem[]> = {};
    for (const it of unchecked) {
      (map[it.aisle || "Other"] ||= []).push(it);
    }
    return map;
  }, [unchecked]);

  const filteredPantry = useMemo(() => {
    if (pantryLocFilter === "all") return pantryItems;
    return pantryItems.filter(
      (it) => it.location.toLowerCase() === pantryLocFilter.toLowerCase()
    );
  }, [pantryItems, pantryLocFilter]);

  const groupedPantry = useMemo(() => {
    const map: Record<string, PantryItem[]> = {};
    for (const it of filteredPantry) {
      (map[it.location || "Fridge"] ||= []).push(it);
    }
    return map;
  }, [filteredPantry]);

  return (
    <div className="space-y-5 max-w-4xl mx-auto">
      {/* Header + Mode Switcher */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-100 flex items-center gap-2.5">
            {view === "groceries" ? (
              <ShoppingCart className="w-6 h-6 text-orange-400" />
            ) : (
              <Archive className="w-6 h-6 text-emerald-400" />
            )}
            Groceries &amp; Pantry
            {expiringSoon.length > 0 && (
              <span className="px-2.5 py-0.5 rounded-full bg-amber-500/20 border border-amber-500/45 text-xs font-semibold text-amber-200">
                {expiringSoon.length} expiring soon
              </span>
            )}
          </h1>
          <p className="text-xs sm:text-sm text-slate-400 mt-0.5">
            Aisle-grouped shopping list that flows straight into your Fridge &amp; Pantry inventory.
          </p>
        </div>

        <div className="w-full sm:w-auto grid grid-cols-2 sm:inline-flex items-center gap-1 rounded-xl border border-slate-800 bg-slate-900 p-1 text-xs font-semibold">
          <button
            type="button"
            onClick={() => switchView("groceries")}
            className={`px-3 py-2 rounded-lg flex items-center justify-center gap-1.5 transition touch-manipulation ${
              view === "groceries"
                ? "bg-orange-500 text-slate-950 font-bold"
                : "text-slate-300 hover:bg-slate-800"
            }`}
          >
            <ShoppingCart className="w-3.5 h-3.5" />
            Shopping List ({unchecked.length})
          </button>
          <button
            type="button"
            onClick={() => switchView("pantry")}
            className={`px-3 py-2 rounded-lg flex items-center justify-center gap-1.5 transition touch-manipulation ${
              view === "pantry"
                ? "bg-emerald-500 text-slate-950 font-bold"
                : "text-slate-300 hover:bg-slate-800"
            }`}
          >
            <Archive className="w-3.5 h-3.5" />
            Fridge &amp; Pantry ({pantryItems.length})
          </button>
        </div>
      </div>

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

      {/* ================================================================= */}
      {/* TAB 1: SHOPPING LIST                                              */}
      {/* ================================================================= */}
      {view === "groceries" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-end gap-2">
            {checked.length > 0 && (
              <>
                <button
                  type="button"
                  onClick={handleMoveToPantry}
                  disabled={movingPantry}
                  className="px-3.5 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-xs flex items-center gap-1.5 transition"
                >
                  {movingPantry ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <PackageCheck className="w-4 h-4" />
                  )}
                  Stock to Pantry ({checked.length})
                </button>
                <button
                  type="button"
                  onClick={handleClearChecked}
                  className="px-3 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200 transition"
                >
                  Clear Checked ({checked.length})
                </button>
              </>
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

          <form
            onSubmit={handleAdd}
            className="bg-[#0d1424] border border-slate-800 rounded-2xl p-3 sm:p-3.5 grid grid-cols-2 sm:grid-cols-12 gap-2"
          >
            <input
              type="number"
              step="any"
              placeholder="Qty"
              value={newAmount}
              onChange={(e) => setNewAmount(e.target.value)}
              className="col-span-1 sm:col-span-2 px-3 py-2 rounded-xl bg-slate-900 border border-slate-800 text-sm text-slate-100"
            />
            <input
              type="text"
              placeholder="Unit (lb, bunch)"
              value={newUnit}
              onChange={(e) => setNewUnit(e.target.value)}
              className="col-span-1 sm:col-span-2 px-3 py-2 rounded-xl bg-slate-900 border border-slate-800 text-sm text-slate-100"
            />
            <input
              type="text"
              placeholder="Item (e.g. shallots, heavy cream, pappardelle)..."
              value={newItemName}
              onChange={(e) => setNewItemName(e.target.value)}
              className="col-span-2 sm:col-span-5 px-3 py-2 rounded-xl bg-slate-900 border border-slate-800 text-sm text-slate-100"
            />
            <select
              value={newAisle}
              onChange={(e) => setNewAisle(e.target.value)}
              className="col-span-1 sm:col-span-2 px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-200"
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
              className="col-span-1 sm:col-span-1 min-h-[40px] py-2 rounded-xl bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-sm flex items-center justify-center touch-manipulation"
            >
              <Plus className="w-4 h-4" />
            </button>
          </form>

          {loading ? (
            <div className="py-12 text-center text-sm text-slate-400">Loading grocery list...</div>
          ) : items.length === 0 ? (
            <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-8 text-center text-sm text-slate-400">
              Your grocery list is spotless. Add items above or push ingredients from your Dinner Hopper or Recipe Vault.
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
                              className="flex-1 flex items-center gap-3.5 text-left py-1 touch-manipulation"
                            >
                              <span className="w-7 h-7 sm:w-6 sm:h-6 rounded-lg border-2 border-slate-600 hover:border-orange-400 flex items-center justify-center shrink-0 transition" />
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
                  <div className="px-4 py-2 bg-slate-900/50 border-b border-slate-800/70 flex items-center justify-between text-xs font-semibold text-slate-400">
                    <span>In Basket ({checked.length})</span>
                    <button
                      type="button"
                      onClick={handleMoveToPantry}
                      disabled={movingPantry}
                      className="text-emerald-300 hover:text-emerald-200 font-bold"
                    >
                      Move to Fridge &amp; Pantry →
                    </button>
                  </div>
                  <div className="divide-y divide-slate-800/50">
                    {checked.map((it) => (
                      <div key={it.id} className="px-4 py-2.5 flex items-center justify-between gap-3 opacity-60">
                        <button
                          type="button"
                          onClick={() => handleToggle(it)}
                          className="flex-1 flex items-center gap-3.5 text-left py-1 touch-manipulation"
                        >
                          <span className="w-7 h-7 sm:w-6 sm:h-6 rounded-lg bg-emerald-500/20 border border-emerald-500/50 text-emerald-300 flex items-center justify-center shrink-0">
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
      )}

      {/* ================================================================= */}
      {/* TAB 2: FRIDGE & PANTRY INVENTORY                                  */}
      {/* ================================================================= */}
      {view === "pantry" && (
        <div className="space-y-4">
          {expiringSoon.length > 0 && (
            <div className="p-4 rounded-2xl bg-amber-500/10 border border-amber-500/35 flex flex-wrap items-center justify-between gap-3">
              <div className="space-y-1">
                <div className="text-xs font-bold uppercase tracking-wider text-amber-300 flex items-center gap-1.5">
                  <AlertTriangle className="w-4 h-4" /> Use Soon ({expiringSoon.length})
                </div>
                <div className="text-xs text-amber-100/90">
                  {expiringSoon.map((x) => x.item_name).slice(0, 6).join(", ")}
                  {expiringSoon.length > 6 ? ` +${expiringSoon.length - 6} more` : ""}
                </div>
              </div>
              <button
                type="button"
                onClick={() => onNavigateHash?.("#/chef/tonight?use_expiring=1")}
                className="px-4 py-2 rounded-xl bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-xs flex items-center gap-1.5 shrink-0"
              >
                <ChefHat className="w-4 h-4" />
                Cook With Expiring Items →
              </button>
            </div>
          )}

          {/* Location Filters + Snap Fridge Photo */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              {["all", ...PANTRY_LOCATIONS].map((loc) => (
                <button
                  key={loc}
                  type="button"
                  onClick={() => setPantryLocFilter(loc)}
                  className={`px-3 py-1 rounded-full text-xs font-semibold border transition ${
                    pantryLocFilter === loc
                      ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                      : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {loc === "all" ? `All (${pantryItems.length})` : loc}
                </button>
              ))}
            </div>

            <div className="w-full sm:w-auto grid grid-cols-2 sm:flex sm:flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setBarcodeModalOpen(true)}
                className="min-h-[40px] px-3.5 py-2 rounded-xl bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-xs font-semibold text-emerald-200 flex items-center justify-center gap-1.5 touch-manipulation"
              >
                <ScanBarcode className="w-4 h-4" />
                Scan Barcode
              </button>

              <label className="min-h-[40px] cursor-pointer px-3.5 py-2 rounded-xl bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-xs font-semibold text-cyan-200 flex items-center justify-center gap-1.5 touch-manipulation">
                {scanningFridge ? <Loader2 className="w-4 h-4 animate-spin" /> : <Camera className="w-4 h-4" />}
                {scanningFridge ? "Scanning Fridge..." : "Snap Fridge Photo"}
                <input
                  type="file"
                  accept="image/*"
                  capture="environment"
                  onChange={handleSnapFridgePhoto}
                  className="hidden"
                />
              </label>
            </div>
          </div>

          {/* Quick Add Pantry Form */}
          <form
            onSubmit={handleAddPantry}
            className="bg-[#0d1424] border border-slate-800 rounded-2xl p-3 sm:p-3.5 grid grid-cols-2 sm:grid-cols-12 gap-2"
          >
            <input
              type="number"
              step="any"
              placeholder="Qty"
              value={pAmount}
              onChange={(e) => setPAmount(e.target.value)}
              className="col-span-1 sm:col-span-1 px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-100"
            />
            <input
              type="text"
              placeholder="Unit"
              value={pUnit}
              onChange={(e) => setPUnit(e.target.value)}
              className="col-span-1 sm:col-span-2 px-3 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-100"
            />
            <input
              type="text"
              placeholder="Stock fridge/pantry (e.g. chicken thighs, baby spinach, cream)..."
              value={pName}
              onChange={(e) => setPName(e.target.value)}
              className="col-span-2 sm:col-span-4 px-3 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-100"
            />
            <select
              value={pLocation}
              onChange={(e) => setPLocation(e.target.value)}
              className="col-span-1 sm:col-span-2 px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-200"
            >
              {PANTRY_LOCATIONS.map((loc) => (
                <option key={loc} value={loc}>
                  {loc}
                </option>
              ))}
            </select>
            <input
              type="date"
              value={pExpires}
              onChange={(e) => setPExpires(e.target.value)}
              title="Optional expiration date (auto-estimated for Fridge items)"
              className="col-span-1 sm:col-span-2 px-2 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-200"
            />
            <button
              type="submit"
              className="col-span-2 sm:col-span-1 min-h-[40px] py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-sm flex items-center justify-center touch-manipulation"
            >
              <Plus className="w-4 h-4" />
            </button>
          </form>

          {filteredPantry.length === 0 ? (
            <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-8 text-center text-sm text-slate-400">
              No items logged in {pantryLocFilter === "all" ? "your kitchen" : pantryLocFilter} yet. Check off groceries or snap a fridge photo above!
            </div>
          ) : (
            <div className="space-y-4">
              {PANTRY_LOCATIONS.map((loc) => {
                const list = groupedPantry[loc];
                if (!list || list.length === 0) return null;
                return (
                  <div key={loc} className="bg-[#0d1424] border border-slate-800 rounded-2xl overflow-hidden">
                    <div className="px-4 py-2.5 bg-slate-900/80 border-b border-slate-800 flex items-center justify-between">
                      <span className="text-xs font-bold uppercase tracking-wider text-emerald-300">{loc}</span>
                      <span className="text-[11px] text-slate-500">{list.length}</span>
                    </div>
                    <div className="divide-y divide-slate-800/70">
                      {list.map((it) => {
                        const qty = formatKitchenAmount(it.amount);
                        const exp = formatExpiryBadge(it);
                        return (
                          <div
                            key={it.id}
                            className="px-4 py-3 flex flex-wrap items-center justify-between gap-2 hover:bg-slate-900/40"
                          >
                            <div className="flex items-center gap-3 min-w-0">
                              <span className="text-sm text-slate-100 font-medium">
                                {(qty || it.unit) && (
                                  <span className="font-bold text-emerald-300 mr-1.5">
                                    {[qty, it.unit].filter(Boolean).join(" ")}
                                  </span>
                                )}
                                {it.item_name}
                              </span>
                              <span className="text-[11px] text-slate-500">{it.aisle}</span>
                            </div>

                            <div className="flex items-center gap-2">
                              {exp && (
                                <span
                                  className={`px-2 py-0.5 rounded-full border text-[11px] font-semibold inline-flex items-center gap-1 ${exp.cls}`}
                                >
                                  <Clock className="w-3 h-3" /> {exp.text}
                                </span>
                              )}
                              <button
                                type="button"
                                onClick={() => handleExtendExpiry(it, 3)}
                                className="px-2 py-0.5 rounded-md bg-slate-800 hover:bg-slate-700 text-[11px] text-slate-300"
                                title="Extend freshness +3 days"
                              >
                                +3d
                              </button>
                              <button
                                type="button"
                                onClick={() => handleDeletePantry(it.id)}
                                className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-rose-500/20 text-[11px] text-slate-300 hover:text-rose-300"
                                title="Mark used up / remove"
                              >
                                Used Up
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      <PantryBarcodeScannerModal
        open={barcodeModalOpen}
        defaultLocation={pantryLocFilter !== "all" ? pantryLocFilter : "Auto"}
        onClose={() => setBarcodeModalOpen(false)}
        onStocked={loadAll}
      />
    </div>
  );
};
