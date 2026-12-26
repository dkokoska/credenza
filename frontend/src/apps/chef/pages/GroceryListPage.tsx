import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Archive,
  Camera,
  Check,
  ChefHat,
  ChevronDown,
  ChevronUp,
  Clock,
  Loader2,
  PackageCheck,
  Plus,
  RefreshCw,
  Save,
  ScanBarcode,
  Search,
  Send,
  ShoppingCart,
  Sparkles,
  Trash2,
} from "lucide-react";
import { getHashQueryParam, setHashQueryParam } from "../../../core/navigation";
import { chefApi } from "../api";
import { PantryBarcodeScannerModal } from "../components/PantryBarcodeScannerModal";
import { PANTRY_CATEGORIES, type GroceryItem, type PantryItem } from "../types";
import { AISLE_ORDER, formatKitchenAmount } from "../utils";

interface Props {
  hash?: string;
  onNavigateHash?: (hash: string) => void;
}

const PANTRY_LOCATIONS = ["Fridge", "Freezer", "Pantry", "Spice Rack"];

const NUTRITION_SOURCE_LABELS: Record<string, string> = {
  openfoodfacts: "Open Food Facts",
  usda: "USDA FDC",
  local: "Local Est.",
  manual: "Manual",
};

function fmtNum(val?: number | null, suffix = ""): string {
  if (val == null || Number.isNaN(val)) return "—";
  const rounded = Number.isInteger(val) ? String(val) : val.toFixed(1).replace(/\.0$/, "");
  return `${rounded}${suffix}`;
}

interface PantryEditDraft {
  category: string;
  location: string;
  canonical_ingredient: string;
  is_cooking_ingredient: boolean;
  serving_size: string;
  calories: string;
  protein_g: string;
  carbs_g: string;
  fat_g: string;
  fiber_g: string;
  sugar_g: string;
  sodium_mg: string;
}

function buildEditDraft(it: PantryItem): PantryEditDraft {
  return {
    category: it.category || "Other",
    location: it.location || "Pantry",
    canonical_ingredient: it.canonical_ingredient || "",
    is_cooking_ingredient: it.is_cooking_ingredient !== false,
    serving_size: it.serving_size || "",
    calories: it.calories != null ? String(it.calories) : "",
    protein_g: it.protein_g != null ? String(it.protein_g) : "",
    carbs_g: it.carbs_g != null ? String(it.carbs_g) : "",
    fat_g: it.fat_g != null ? String(it.fat_g) : "",
    fiber_g: it.fiber_g != null ? String(it.fiber_g) : "",
    sugar_g: it.sugar_g != null ? String(it.sugar_g) : "",
    sodium_mg: it.sodium_mg != null ? String(it.sodium_mg) : "",
  };
}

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
  const [pantryCatFilter, setPantryCatFilter] = useState("all");
  const [pantrySearch, setPantrySearch] = useState("");
  const [pantryCookingOnly, setPantryCookingOnly] = useState(false);
  const [selectedPantryIds, setSelectedPantryIds] = useState<Set<number>>(new Set());
  const [pantryGroupBy, setPantryGroupBy] = useState<"location" | "category">("location");
  const [pName, setPName] = useState("");
  const [pAmount, setPAmount] = useState("");
  const [pUnit, setPUnit] = useState("");
  const [pLocation, setPLocation] = useState("Fridge");
  const [pCategory, setPCategory] = useState("");
  const [pExpires, setPExpires] = useState("");
  const [scanningFridge, setScanningFridge] = useState(false);
  const [barcodeModalOpen, setBarcodeModalOpen] = useState(false);
  const [expandedPantryId, setExpandedPantryId] = useState<number | null>(null);
  const [editDraft, setEditDraft] = useState<PantryEditDraft | null>(null);
  const [savingPantryId, setSavingPantryId] = useState<number | null>(null);
  const [refreshingNutId, setRefreshingNutId] = useState<number | null>(null);
  const [backfillingNut, setBackfillingNut] = useState(false);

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
      const added = await chefApi.addPantryItem({
        item_name: pName.trim(),
        amount: pAmount ? Number(pAmount) : null,
        unit: pUnit.trim(),
        location: pLocation,
        ...(pCategory ? { category: pCategory } : {}),
        auto_nutrition: true,
        ...(pExpires.trim() ? { expires_on: pExpires.trim() } : {}),
      });
      setPName("");
      setPAmount("");
      setPUnit("");
      setPCategory("");
      setPExpires("");
      const updated = await chefApi.listPantry();
      setPantryItems(updated);
      const calMsg = added.calories != null ? ` (${fmtNum(added.calories)} kcal)` : "";
      setNotice(`Stocked ${added.item_name} in ${added.category || added.location}${calMsg}.`);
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

  const toggleExpandPantry = (it: PantryItem) => {
    if (expandedPantryId === it.id) {
      setExpandedPantryId(null);
      setEditDraft(null);
    } else {
      setExpandedPantryId(it.id);
      setEditDraft(buildEditDraft(it));
    }
  };

  const parseDraftNum = (raw: string): number | null => {
    const t = raw.trim();
    if (!t) return null;
    const n = Number(t);
    return Number.isFinite(n) && n >= 0 ? n : null;
  };

  const handleSavePantryDetails = async (item: PantryItem) => {
    if (!editDraft) return;
    setSavingPantryId(item.id);
    setError(null);
    try {
      const updated = await chefApi.updatePantryItem(item.id, {
        category: editDraft.category,
        location: editDraft.location,
        canonical_ingredient: editDraft.canonical_ingredient.trim().toLowerCase(),
        is_cooking_ingredient: editDraft.is_cooking_ingredient,
        serving_size: editDraft.serving_size.trim(),
        calories: parseDraftNum(editDraft.calories),
        protein_g: parseDraftNum(editDraft.protein_g),
        carbs_g: parseDraftNum(editDraft.carbs_g),
        fat_g: parseDraftNum(editDraft.fat_g),
        fiber_g: parseDraftNum(editDraft.fiber_g),
        sugar_g: parseDraftNum(editDraft.sugar_g),
        sodium_mg: parseDraftNum(editDraft.sodium_mg),
      });
      setPantryItems((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      setEditDraft(buildEditDraft(updated));
      setNotice(`Saved nutrition & category for ${updated.item_name}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed updating pantry item");
    } finally {
      setSavingPantryId(null);
    }
  };

  const handleRefreshNutrition = async (item: PantryItem) => {
    setRefreshingNutId(item.id);
    setError(null);
    try {
      const updated = await chefApi.refreshPantryNutrition(item.id);
      setPantryItems((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      if (expandedPantryId === item.id) {
        setEditDraft(buildEditDraft(updated));
      }
      setNotice(
        updated.calories != null
          ? `Updated nutrition for ${updated.item_name} (${fmtNum(updated.calories)} kcal · ${NUTRITION_SOURCE_LABELS[updated.nutrition_source || ""] || updated.nutrition_source || "lookup"}).`
          : `No nutrition data found yet for ${updated.item_name} — you can enter it manually.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Nutrition refresh failed");
    } finally {
      setRefreshingNutId(null);
    }
  };

  const handleBackfillNutrition = async () => {
    setBackfillingNut(true);
    setError(null);
    try {
      const res = await chefApi.backfillPantryNutrition(false);
      const updatedList = await chefApi.listPantry();
      setPantryItems(updatedList);
      setNotice(`Looked up nutrition for ${res.updated}/${res.processed} pantry item(s).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Backfill failed");
    } finally {
      setBackfillingNut(false);
    }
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

  const categoryCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const it of pantryItems) {
      const cat = it.category || "Other";
      counts[cat] = (counts[cat] || 0) + 1;
    }
    return counts;
  }, [pantryItems]);

  const missingNutritionCount = useMemo(
    () => pantryItems.filter((it) => it.calories == null).length,
    [pantryItems]
  );

  const cookingPantryCount = useMemo(
    () => pantryItems.filter((it) => it.is_cooking_ingredient !== false).length,
    [pantryItems]
  );

  const toggleSelectPantry = (id: number) => {
    setSelectedPantryIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const handleLowToCart = async (item: PantryItem) => {
    const label = (item.canonical_ingredient || item.item_name).trim();
    try {
      await chefApi.addGroceryItem({ item_name: label });
      const nextG = await chefApi.listGroceries();
      setItems(nextG);
      setNotice(`Added "${label}" to Shopping List.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed adding item to Shopping List");
    }
  };

  const handleFindWithSelected = () => {
    const terms = Array.from(
      new Set(
        pantryItems
          .filter((it) => selectedPantryIds.has(it.id))
          .map((it) => (it.canonical_ingredient || it.item_name).trim().toLowerCase())
          .filter(Boolean)
      )
    );
    if (terms.length === 0) return;
    onNavigateHash?.(`#/chef/tonight?ingredients=${encodeURIComponent(terms.join(","))}`);
  };

  const filteredPantry = useMemo(() => {
    const needle = pantrySearch.trim().toLowerCase();
    return pantryItems.filter((it) => {
      if (pantryCookingOnly && it.is_cooking_ingredient === false) {
        return false;
      }
      if (
        pantryLocFilter !== "all" &&
        it.location.toLowerCase() !== pantryLocFilter.toLowerCase()
      ) {
        return false;
      }
      if (
        pantryCatFilter !== "all" &&
        (it.category || "Other").toLowerCase() !== pantryCatFilter.toLowerCase()
      ) {
        return false;
      }
      if (needle) {
        const hay = `${it.item_name} ${it.canonical_ingredient || ""} ${it.category || ""} ${it.location || ""}`.toLowerCase();
        if (!hay.includes(needle)) return false;
      }
      return true;
    });
  }, [pantryItems, pantryLocFilter, pantryCatFilter, pantryCookingOnly, pantrySearch]);

  const groupedPantry = useMemo(() => {
    const map: Record<string, PantryItem[]> = {};
    for (const it of filteredPantry) {
      const key = pantryGroupBy === "category" ? it.category || "Other" : it.location || "Fridge";
      (map[key] ||= []).push(it);
    }
    return map;
  }, [filteredPantry, pantryGroupBy]);

  const groupKeys = useMemo(() => {
    return pantryGroupBy === "category" ? [...PANTRY_CATEGORIES] : PANTRY_LOCATIONS;
  }, [pantryGroupBy]);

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

          {/* Location Filters + Category Filter + Group Toggle + Actions */}
          <div className="space-y-2.5">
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

            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2 flex-1 min-w-[240px]">
                <div className="relative flex-1 min-w-[180px] max-w-xs">
                  <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    placeholder="Search pantry items..."
                    value={pantrySearch}
                    onChange={(e) => setPantrySearch(e.target.value)}
                    className="w-full pl-8 pr-2.5 py-1.5 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-100 placeholder-slate-500"
                  />
                </div>

                <button
                  type="button"
                  onClick={() => setPantryCookingOnly((v) => !v)}
                  className={`px-2.5 py-1.5 rounded-xl border text-xs font-semibold transition ${
                    pantryCookingOnly
                      ? "bg-orange-500/20 border-orange-500/45 text-orange-200"
                      : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                  title="Hide ready-to-eat meals and snacks from recipe matching"
                >
                  {pantryCookingOnly
                    ? `Cooking Only (${cookingPantryCount})`
                    : `All (${pantryItems.length})`}
                </button>

                <select
                  value={pantryCatFilter}
                  onChange={(e) => setPantryCatFilter(e.target.value)}
                  className="px-2.5 py-1.5 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-200"
                >
                  <option value="all">All Categories ({pantryItems.length})</option>
                  {PANTRY_CATEGORIES.map((cat) => (
                    <option key={cat} value={cat}>
                      {cat} ({categoryCounts[cat] || 0})
                    </option>
                  ))}
                </select>

                <div className="inline-flex items-center rounded-xl border border-slate-800 bg-slate-900 p-0.5 text-[11px] font-semibold">
                  {(
                    [
                      { k: "location", label: "By Location" },
                      { k: "category", label: "By Category" },
                    ] as const
                  ).map((mode) => (
                    <button
                      key={mode.k}
                      type="button"
                      onClick={() => setPantryGroupBy(mode.k)}
                      className={`px-2.5 py-1 rounded-lg transition ${
                        pantryGroupBy === mode.k
                          ? "bg-violet-500/25 text-violet-200"
                          : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {mode.label}
                    </button>
                  ))}
                </div>
              </div>

              {missingNutritionCount > 0 && (
                <button
                  type="button"
                  disabled={backfillingNut}
                  onClick={() => void handleBackfillNutrition()}
                  className="px-3 py-1.5 rounded-xl bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/35 text-xs font-semibold text-amber-200 inline-flex items-center gap-1.5 disabled:opacity-60"
                >
                  {backfillingNut ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Sparkles className="w-3.5 h-3.5" />
                  )}
                  Lookup Nutrition ({missingNutritionCount})
                </button>
              )}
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
              className="col-span-1 sm:col-span-1 px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-100"
            />
            <input
              type="text"
              placeholder="Stock item (auto-looks up nutrition & category)..."
              value={pName}
              onChange={(e) => setPName(e.target.value)}
              className="col-span-2 sm:col-span-3 px-3 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-100"
            />
            <select
              value={pCategory}
              onChange={(e) => setPCategory(e.target.value)}
              className="col-span-1 sm:col-span-2 px-2 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-200"
              title="Category (leave Auto to classify automatically)"
            >
              <option value="">Auto Category</option>
              {PANTRY_CATEGORIES.map((cat) => (
                <option key={cat} value={cat}>
                  {cat}
                </option>
              ))}
            </select>
            <select
              value={pLocation}
              onChange={(e) => setPLocation(e.target.value)}
              className="col-span-1 sm:col-span-2 px-2 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-200"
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
              className="col-span-1 sm:col-span-1 min-h-[40px] py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-sm flex items-center justify-center touch-manipulation"
            >
              <Plus className="w-4 h-4" />
            </button>
          </form>

          {selectedPantryIds.size > 0 && (
            <div className="sticky top-2 z-10 px-4 py-2.5 rounded-xl bg-orange-950/95 border border-orange-500/50 backdrop-blur flex flex-wrap items-center justify-between gap-2 shadow-lg">
              <span className="text-xs font-semibold text-orange-200">
                {selectedPantryIds.size} item(s) selected
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setSelectedPantryIds(new Set())}
                  className="px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 text-xs text-slate-300"
                >
                  Clear
                </button>
                <button
                  type="button"
                  onClick={handleFindWithSelected}
                  className="px-3.5 py-1.5 rounded-lg bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-xs flex items-center gap-1.5"
                >
                  <ChefHat className="w-3.5 h-3.5" />
                  Find Recipes With Selected ({selectedPantryIds.size}) →
                </button>
              </div>
            </div>
          )}

          {filteredPantry.length === 0 ? (
            <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-8 text-center text-sm text-slate-400">
              No items logged matching these filters. Check off groceries, scan a barcode, or add an item above!
            </div>
          ) : (
            <div className="space-y-4">
              {groupKeys.map((grp) => {
                const list = groupedPantry[grp];
                if (!list || list.length === 0) return null;
                return (
                  <div key={grp} className="bg-[#0d1424] border border-slate-800 rounded-2xl overflow-hidden">
                    <div className="px-4 py-2.5 bg-slate-900/80 border-b border-slate-800 flex items-center justify-between">
                      <span className={`text-xs font-bold uppercase tracking-wider ${pantryGroupBy === "category" ? "text-violet-300" : "text-emerald-300"}`}>
                        {grp}
                      </span>
                      <span className="text-[11px] text-slate-500">{list.length}</span>
                    </div>
                    <div className="divide-y divide-slate-800/70">
                      {list.map((it) => {
                        const qty = formatKitchenAmount(it.amount);
                        const exp = formatExpiryBadge(it);
                        const isExpanded = expandedPantryId === it.id;
                        const hasMacros = it.calories != null;
                        const isRefreshing = refreshingNutId === it.id;
                        return (
                          <div key={it.id} className="hover:bg-slate-900/35">
                            <div className="px-4 py-3 flex flex-wrap items-center justify-between gap-2">
                              <input
                                type="checkbox"
                                checked={selectedPantryIds.has(it.id)}
                                onChange={() => toggleSelectPantry(it.id)}
                                aria-label={`Select ${it.item_name}`}
                                className="rounded border-slate-600 bg-slate-900 text-orange-500 shrink-0"
                              />
                              <button
                                type="button"
                                onClick={() => toggleExpandPantry(it)}
                                className="flex-1 min-w-[200px] flex flex-wrap items-center gap-2 text-left"
                              >
                                <span className="text-sm text-slate-100 font-medium">
                                  {(qty || it.unit) && (
                                    <span className="font-bold text-emerald-300 mr-1.5">
                                      {[qty, it.unit].filter(Boolean).join(" ")}
                                    </span>
                                  )}
                                  {it.item_name}
                                </span>
                                {it.is_cooking_ingredient === false ? (
                                  <span className="px-2 py-0.5 rounded-full bg-slate-800 border border-slate-700 text-[10px] text-slate-400">
                                    Ready-to-eat
                                  </span>
                                ) : it.canonical_ingredient &&
                                  it.canonical_ingredient.toLowerCase() !== it.item_name.trim().toLowerCase() ? (
                                  <span
                                    className="px-2 py-0.5 rounded-full bg-emerald-500/10 border border-emerald-500/25 text-[10px] text-emerald-300"
                                    title="Canonical name used for recipe matching"
                                  >
                                    → {it.canonical_ingredient}
                                  </span>
                                ) : null}
                                <span className="px-2 py-0.5 rounded-full bg-violet-500/15 border border-violet-500/30 text-[10px] font-semibold text-violet-200">
                                  {it.category || "Other"}
                                </span>
                                {pantryGroupBy === "category" && (
                                  <span className="text-[10px] text-slate-500">{it.location}</span>
                                )}
                                {hasMacros ? (
                                  <span className="inline-flex flex-wrap items-center gap-1 px-2 py-0.5 rounded-full bg-slate-900 border border-slate-700/80 text-[10px] text-slate-300 tabular-nums">
                                    <strong className="text-amber-300">{fmtNum(it.calories)} kcal</strong>
                                    <span className="text-slate-600">·</span>
                                    <span>{fmtNum(it.protein_g, "g")} P</span>
                                    <span className="text-slate-600">·</span>
                                    <span>{fmtNum(it.carbs_g, "g")} C</span>
                                    <span className="text-slate-600">·</span>
                                    <span>{fmtNum(it.fat_g, "g")} F</span>
                                  </span>
                                ) : (
                                  <span className="px-2 py-0.5 rounded-full bg-slate-900/70 border border-slate-800 text-[10px] text-slate-500">
                                    No macros
                                  </span>
                                )}
                                {isExpanded ? (
                                  <ChevronUp className="w-3.5 h-3.5 text-slate-500" />
                                ) : (
                                  <ChevronDown className="w-3.5 h-3.5 text-slate-500" />
                                )}
                              </button>

                              <div className="flex items-center gap-2 shrink-0">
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
                                {it.is_cooking_ingredient !== false && (
                                  <button
                                    type="button"
                                    onClick={() =>
                                      onNavigateHash?.(
                                        `#/chef/tonight?ingredients=${encodeURIComponent(
                                          (it.canonical_ingredient || it.item_name).trim().toLowerCase()
                                        )}`
                                      )
                                    }
                                    className="px-2 py-1 rounded-lg bg-orange-500/15 hover:bg-orange-500/25 border border-orange-500/30 text-[11px] text-orange-200 inline-flex items-center gap-1"
                                    title="Find recipes using this item"
                                  >
                                    <ChefHat className="w-3 h-3" />
                                    Cook
                                  </button>
                                )}
                                <button
                                  type="button"
                                  onClick={() => void handleLowToCart(it)}
                                  className="px-2 py-1 rounded-lg bg-slate-800 hover:bg-amber-500/20 text-[11px] text-slate-300 hover:text-amber-200"
                                  title="Running low — add to Shopping List"
                                >
                                  Low → Cart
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

                            {isExpanded && editDraft && (
                              <div className="px-4 pb-3.5 pt-2 bg-slate-950/55 border-t border-slate-800/70 space-y-3 text-xs">
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
                                    <span className="font-bold uppercase tracking-wider text-slate-300">
                                      Nutrition Facts &amp; Category
                                    </span>
                                    {it.nutrition_source && (
                                      <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 text-[10px]">
                                        {NUTRITION_SOURCE_LABELS[it.nutrition_source] || it.nutrition_source}
                                      </span>
                                    )}
                                    {it.barcode && (
                                      <span className="text-[10px] text-slate-500 font-mono">
                                        UPC {it.barcode}
                                      </span>
                                    )}
                                  </div>
                                  <div className="flex items-center gap-2">
                                    <button
                                      type="button"
                                      disabled={isRefreshing}
                                      onClick={() => void handleRefreshNutrition(it)}
                                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] text-slate-200 disabled:opacity-50"
                                    >
                                      <RefreshCw className={`w-3 h-3 ${isRefreshing ? "animate-spin" : ""}`} />
                                      Refresh Lookup
                                    </button>
                                    <button
                                      type="button"
                                      disabled={savingPantryId === it.id}
                                      onClick={() => void handleSavePantryDetails(it)}
                                      className="inline-flex items-center gap-1 px-3 py-1 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-[11px] disabled:opacity-50"
                                    >
                                      {savingPantryId === it.id ? (
                                        <Loader2 className="w-3 h-3 animate-spin" />
                                      ) : (
                                        <Save className="w-3 h-3" />
                                      )}
                                      Save
                                    </button>
                                  </div>
                                </div>

                                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                                  <label className="space-y-1">
                                    <span className="text-[10px] text-slate-500 uppercase">Category</span>
                                    <select
                                      value={editDraft.category}
                                      onChange={(e) =>
                                        setEditDraft((prev) =>
                                          prev ? { ...prev, category: e.target.value } : prev
                                        )
                                      }
                                      className="w-full px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                                    >
                                      {PANTRY_CATEGORIES.map((cat) => (
                                        <option key={cat} value={cat}>
                                          {cat}
                                        </option>
                                      ))}
                                    </select>
                                  </label>

                                  <label className="space-y-1">
                                    <span className="text-[10px] text-slate-500 uppercase">Location</span>
                                    <select
                                      value={editDraft.location}
                                      onChange={(e) =>
                                        setEditDraft((prev) =>
                                          prev ? { ...prev, location: e.target.value } : prev
                                        )
                                      }
                                      className="w-full px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                                    >
                                      {PANTRY_LOCATIONS.map((loc) => (
                                        <option key={loc} value={loc}>
                                          {loc}
                                        </option>
                                      ))}
                                    </select>
                                  </label>

                                  <label className="space-y-1 col-span-2">
                                    <span className="text-[10px] text-slate-500 uppercase">Serving Size</span>
                                    <input
                                      type="text"
                                      placeholder="e.g. 0.25 cup (60 g)"
                                      value={editDraft.serving_size}
                                      onChange={(e) =>
                                        setEditDraft((prev) =>
                                          prev ? { ...prev, serving_size: e.target.value } : prev
                                        )
                                      }
                                      className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                                    />
                                  </label>
                                </div>

                                <div className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-end">
                                  <label className="space-y-1 sm:col-span-7">
                                    <span className="text-[10px] text-slate-500 uppercase">
                                      Recipe Match Name (Canonical)
                                    </span>
                                    <input
                                      type="text"
                                      placeholder="e.g. balsamic vinegar, marinara sauce"
                                      value={editDraft.canonical_ingredient}
                                      onChange={(e) =>
                                        setEditDraft((prev) =>
                                          prev ? { ...prev, canonical_ingredient: e.target.value } : prev
                                        )
                                      }
                                      className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                                    />
                                  </label>
                                  <label className="sm:col-span-5 inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-200 cursor-pointer">
                                    <input
                                      type="checkbox"
                                      checked={editDraft.is_cooking_ingredient}
                                      onChange={(e) =>
                                        setEditDraft((prev) =>
                                          prev ? { ...prev, is_cooking_ingredient: e.target.checked } : prev
                                        )
                                      }
                                      className="rounded border-slate-600 bg-slate-950 text-emerald-500"
                                    />
                                    <span>Include in Recipe Matching</span>
                                  </label>
                                </div>

                                <div className="grid grid-cols-2 sm:grid-cols-7 gap-2">
                                  {(
                                    [
                                      { k: "calories", label: "kcal" },
                                      { k: "protein_g", label: "Protein (g)" },
                                      { k: "carbs_g", label: "Carbs (g)" },
                                      { k: "fat_g", label: "Fat (g)" },
                                      { k: "fiber_g", label: "Fiber (g)" },
                                      { k: "sugar_g", label: "Sugar (g)" },
                                      { k: "sodium_mg", label: "Sodium (mg)" },
                                    ] as const
                                  ).map((field) => (
                                    <label key={field.k} className="space-y-1">
                                      <span className="text-[10px] text-slate-500">{field.label}</span>
                                      <input
                                        type="number"
                                        step="any"
                                        min="0"
                                        placeholder="—"
                                        value={editDraft[field.k]}
                                        onChange={(e) =>
                                          setEditDraft((prev) =>
                                            prev ? { ...prev, [field.k]: e.target.value } : prev
                                          )
                                        }
                                        className="w-full px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100 tabular-nums"
                                      />
                                    </label>
                                  ))}
                                </div>
                              </div>
                            )}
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
