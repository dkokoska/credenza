import React, { useEffect, useState } from "react";
import { Check, Loader2, PackageCheck, ShoppingCart, X } from "lucide-react";
import { chefApi } from "../api";

type ActionChoice = "keep" | "used" | "rebuy";

interface MatchedPantryRow {
  pantryId: number;
  itemName: string;
  canonical: string;
  location: string;
  usedInRecipe: string;
}

interface Props {
  open: boolean;
  recipeId: number | null;
  recipeTitle: string;
  servings?: number;
  onClose: () => void;
  onCompleted: (summary: string) => void;
}

export const PostCookPantryModal: React.FC<Props> = ({
  open,
  recipeId,
  recipeTitle,
  onClose,
  onCompleted,
}) => {
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [rows, setRows] = useState<MatchedPantryRow[]>([]);
  const [choices, setChoices] = useState<Record<number, ActionChoice>>({});
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open || !recipeId) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    chefApi
      .getRecipePantryCheck(recipeId, false)
      .then((res) => {
        if (cancelled) return;
        const byId = new Map<number, MatchedPantryRow>();
        for (const ing of res.ingredients || []) {
          if (ing.status !== "pantry" || ing.matched_pantry_id == null) continue;
          if (byId.has(ing.matched_pantry_id)) continue;
          byId.set(ing.matched_pantry_id, {
            pantryId: ing.matched_pantry_id,
            itemName: ing.matched_item_name || ing.item,
            canonical: ing.matched_canonical || ing.matched_item_name || ing.item,
            location: ing.matched_location || "Pantry",
            usedInRecipe: ing.item,
          });
        }
        const list = Array.from(byId.values());
        setRows(list);
        const defaults: Record<number, ActionChoice> = {};
        for (const row of list) {
          defaults[row.pantryId] =
            row.location.toLowerCase() === "fridge" ? "used" : "keep";
        }
        setChoices(defaults);
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Could not check pantry items");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, recipeId]);

  if (!open || !recipeId) return null;

  const handleApply = async () => {
    setSaving(true);
    setError(null);
    let removed = 0;
    let addedToCart = 0;
    try {
      for (const row of rows) {
        const action = choices[row.pantryId] || "keep";
        if (action === "used" || action === "rebuy") {
          await chefApi.deletePantryItem(row.pantryId);
          removed += 1;
        }
        if (action === "rebuy") {
          await chefApi.addGroceryItem({
            item_name: row.canonical || row.itemName,
          });
          addedToCart += 1;
        }
      }
      const parts: string[] = [];
      if (removed > 0) parts.push(`removed ${removed} used item(s)`);
      if (addedToCart > 0) parts.push(`added ${addedToCart} to Groceries`);
      const summary =
        parts.length > 0
          ? `Pantry updated: ${parts.join(" · ")}.`
          : "Pantry left unchanged.";
      onCompleted(summary);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed updating pantry");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-lg rounded-2xl bg-[#0d1424] border border-slate-700 shadow-2xl overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-800 flex items-start justify-between gap-3">
          <div>
            <h3 className="text-base font-bold text-slate-100 flex items-center gap-2">
              <PackageCheck className="w-5 h-5 text-emerald-400" />
              Used From Your Pantry?
            </h3>
            <p className="text-xs text-slate-400 mt-0.5 line-clamp-1">{recipeTitle}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-400 hover:text-slate-100"
            aria-label="Close"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 space-y-3 max-h-[60vh] overflow-y-auto">
          {error && (
            <div className="px-3 py-2 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
              {error}
            </div>
          )}

          {loading ? (
            <div className="py-8 flex items-center justify-center gap-2 text-xs text-slate-400">
              <Loader2 className="w-4 h-4 animate-spin text-emerald-400" />
              Checking matched Fridge &amp; Pantry items...
            </div>
          ) : rows.length === 0 ? (
            <div className="py-6 text-center text-xs text-slate-400">
              No stocked Fridge or Pantry items matched this recipe&apos;s ingredients.
            </div>
          ) : (
            <div className="space-y-2">
              <p className="text-[11px] text-slate-400">
                Fridge items default to <strong className="text-emerald-300">Used Up</strong>; Pantry jars default to{" "}
                <strong className="text-slate-200">Keep</strong>. Adjust anything before applying.
              </p>
              {rows.map((row) => {
                const choice = choices[row.pantryId] || "keep";
                return (
                  <div
                    key={row.pantryId}
                    className="rounded-xl bg-slate-900/80 border border-slate-800 p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-medium text-slate-100 truncate">
                          {row.itemName}
                        </span>
                        <span
                          className={`px-1.5 py-0.5 rounded text-[10px] font-semibold shrink-0 ${
                            row.location.toLowerCase() === "fridge"
                              ? "bg-cyan-500/15 text-cyan-300 border border-cyan-500/30"
                              : "bg-slate-800 text-slate-300 border border-slate-700"
                          }`}
                        >
                          {row.location}
                        </span>
                      </div>
                      <div className="text-[11px] text-slate-500 truncate">
                        Matched: {row.usedInRecipe}
                      </div>
                    </div>

                    <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-[11px] shrink-0">
                      {(
                        [
                          { id: "keep", label: "Keep" },
                          { id: "used", label: "Used Up" },
                          { id: "rebuy", label: "+ Rebuy" },
                        ] as const
                      ).map((opt) => (
                        <button
                          key={opt.id}
                          type="button"
                          onClick={() =>
                            setChoices((prev) => ({ ...prev, [row.pantryId]: opt.id }))
                          }
                          className={`px-2.5 py-1 rounded-md font-semibold flex items-center gap-1 transition ${
                            choice === opt.id
                              ? opt.id === "rebuy"
                                ? "bg-amber-500 text-slate-950"
                                : opt.id === "used"
                                ? "bg-emerald-500 text-slate-950"
                                : "bg-slate-700 text-slate-100"
                              : "text-slate-400 hover:text-slate-200"
                          }`}
                        >
                          {opt.id === "rebuy" && <ShoppingCart className="w-3 h-3" />}
                          {opt.label}
                        </button>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <div className="px-5 py-3.5 border-t border-slate-800 bg-slate-950/60 flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="px-3.5 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-slate-200"
          >
            {rows.length === 0 ? "Done" : "Skip"}
          </button>
          {rows.length > 0 && (
            <button
              type="button"
              disabled={saving || loading}
              onClick={() => void handleApply()}
              className="px-4 py-1.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-slate-950 font-bold text-xs flex items-center gap-1.5"
            >
              {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />}
              Apply &amp; Finish
            </button>
          )}
        </div>
      </div>
    </div>
  );
};
