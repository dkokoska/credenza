"""Keyless nutrition lookup for Chef pantry items (Open Food Facts, USDA FDC, local table)."""

from __future__ import annotations

import os
import re
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional

import requests

from .db import classify_pantry_category, normalize_barcode, update_pantry_item
from .nutrition_engine import _NUTRITION_TABLE

_HEADERS = {
    "User-Agent": "CredenzaChef/1.0 (local-kitchen-inventory)",
    "Accept": "application/json",
}

_USDA_LOCK = threading.Lock()
_USDA_COOLDOWN_UNTIL = 0.0


def _num(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    try:
        n = float(val)
        return round(n, 2) if n == n and n >= 0 else None
    except (TypeError, ValueError):
        return None


def empty_nutrition() -> Dict[str, Any]:
    return {
        "serving_size": "",
        "calories": None,
        "protein_g": None,
        "carbs_g": None,
        "fat_g": None,
        "fiber_g": None,
        "sugar_g": None,
        "sodium_mg": None,
        "nutrition_source": "",
    }


def extract_off_nutrition(prod: Dict[str, Any]) -> Dict[str, Any]:
    """Extract normalized per-serving (or per-100g fallback) nutrition from an Open Food Facts product."""
    out = empty_nutrition()
    if not isinstance(prod, dict):
        return out
    nut = prod.get("nutriments")
    if not isinstance(nut, dict):
        return out

    raw_srv = str(prod.get("serving_size") or "").strip()
    use_serving = any(
        _num(nut.get(k)) is not None
        for k in ("energy-kcal_serving", "proteins_serving", "carbohydrates_serving", "fat_serving")
    )
    suffix = "_serving" if use_serving else "_100g"
    serving_label = raw_srv if (use_serving and raw_srv) else ("100 g" if not use_serving else "1 serving")

    kcal = _num(nut.get(f"energy-kcal{suffix}"))
    if kcal is None:
        kj = _num(nut.get(f"energy{suffix}"))
        if kj is not None:
            kcal = round(kj / 4.184, 1)

    protein = _num(nut.get(f"proteins{suffix}"))
    carbs = _num(nut.get(f"carbohydrates{suffix}"))
    fat = _num(nut.get(f"fat{suffix}"))
    fiber = _num(nut.get(f"fiber{suffix}"))
    sugar = _num(nut.get(f"sugars{suffix}"))

    sodium_g = _num(nut.get(f"sodium{suffix}"))
    if sodium_g is not None:
        sodium_mg: Optional[float] = round(sodium_g * 1000.0, 1)
    else:
        salt_g = _num(nut.get(f"salt{suffix}"))
        sodium_mg = round(salt_g * 400.0, 1) if salt_g is not None else None

    if all(v is None for v in (kcal, protein, carbs, fat, fiber, sugar, sodium_mg)):
        return out

    out.update(
        {
            "serving_size": serving_label[:60],
            "calories": round(kcal, 1) if kcal is not None else None,
            "protein_g": round(protein, 1) if protein is not None else None,
            "carbs_g": round(carbs, 1) if carbs is not None else None,
            "fat_g": round(fat, 1) if fat is not None else None,
            "fiber_g": round(fiber, 1) if fiber is not None else None,
            "sugar_g": round(sugar, 1) if sugar is not None else None,
            "sodium_mg": round(sodium_mg, 1) if sodium_mg is not None else None,
            "nutrition_source": "openfoodfacts",
        }
    )
    return out


def _fetch_usda_nutrition(query: str, api_key: Optional[str] = None) -> Optional[Dict[str, Any]]:
    global _USDA_COOLDOWN_UNTIL
    if os.environ.get("CREDENZA_TESTING") == "1":
        return None
    clean_q = re.sub(r"\s+", " ", (query or "").strip())
    if not clean_q:
        return None

    now_mono = time.monotonic()
    with _USDA_LOCK:
        if now_mono < _USDA_COOLDOWN_UNTIL:
            return None

    key = (api_key or os.environ.get("USDA_FDC_API_KEY") or "DEMO_KEY").strip() or "DEMO_KEY"
    try:
        resp = requests.get(
            "https://api.nal.usda.gov/fdc/v1/foods/search",
            params={"api_key": key, "query": clean_q, "pageSize": 5},
            headers=_HEADERS,
            timeout=6,
        )
        resp.encoding = "utf-8"
        if resp.status_code == 429 or resp.headers.get("X-RateLimit-Remaining") == "0":
            with _USDA_LOCK:
                _USDA_COOLDOWN_UNTIL = time.monotonic() + 300.0
        if resp.status_code != 200:
            return None
        foods = (resp.json() or {}).get("foods") or []
    except Exception:
        return None

    if not isinstance(foods, list) or not foods:
        return None

    q_low = clean_q.lower()
    best = None
    for f in foods:
        if not isinstance(f, dict):
            continue
        desc = str(f.get("description") or "").lower()
        if q_low in desc:
            best = f
            break
    if best is None:
        best = foods[0] if isinstance(foods[0], dict) else None
    if not best:
        return None

    nuts: Dict[str, float] = {}
    for n in (best.get("foodNutrients") or []):
        if not isinstance(n, dict):
            continue
        nm = str(n.get("nutrientName") or "").strip().lower()
        nv = _num(n.get("value"))
        if nm and nv is not None:
            nuts[nm] = nv

    kcal_100 = nuts.get("energy")
    pro_100 = nuts.get("protein")
    carb_100 = nuts.get("carbohydrate, by difference")
    fat_100 = nuts.get("total lipid (fat)")
    fib_100 = nuts.get("fiber, total dietary")
    sug_100 = nuts.get("total sugars")
    sod_100 = nuts.get("sodium, na")

    if all(v is None for v in (kcal_100, pro_100, carb_100, fat_100)):
        return None

    srv_raw = _num(best.get("servingSize"))
    srv_unit = str(best.get("servingSizeUnit") or "").strip().lower()
    if srv_raw is not None and srv_raw > 0 and srv_unit in ("g", "ml", "grm"):
        scale = srv_raw / 100.0
        unit_label = "g" if srv_unit == "grm" else srv_unit
        srv_label = f"{int(round(srv_raw))} {unit_label}"
    else:
        scale = 1.0
        srv_label = "100 g"

    def _sc(val: Optional[float]) -> Optional[float]:
        return round(val * scale, 1) if val is not None else None

    food_cat = str(best.get("foodCategory") or "").strip()
    return {
        "serving_size": srv_label,
        "calories": _sc(kcal_100),
        "protein_g": _sc(pro_100),
        "carbs_g": _sc(carb_100),
        "fat_g": _sc(fat_100),
        "fiber_g": _sc(fib_100),
        "sugar_g": _sc(sug_100),
        "sodium_mg": _sc(sod_100),
        "nutrition_source": "usda",
        "category_hint": food_cat,
    }


def _lookup_local_nutrition(item_name: str) -> Optional[Dict[str, Any]]:
    low = re.sub(r"[^a-z0-9 ]+", " ", (item_name or "").lower()).strip()
    if not low:
        return None
    best_key = ""
    best_row = None
    for key, vals in _NUTRITION_TABLE.items():
        if re.search(rf"\b{re.escape(key)}\b", low):
            if len(key) > len(best_key):
                best_key = key
                best_row = vals
    if best_row is None:
        return None
    kcal, pro, carb, fat, _fclass, _pg = best_row
    return {
        "serving_size": "100 g",
        "calories": round(float(kcal), 1),
        "protein_g": round(float(pro), 1),
        "carbs_g": round(float(carb), 1),
        "fat_g": round(float(fat), 1),
        "fiber_g": None,
        "sugar_g": None,
        "sodium_mg": None,
        "nutrition_source": "local",
    }


def _find_cache_row(conn: sqlite3.Connection, item_name: str, barcode: str) -> Optional[sqlite3.Row]:
    clean_bc = (barcode or "").strip()
    if clean_bc:
        try:
            code = normalize_barcode(clean_bc)
            row = conn.execute("SELECT * FROM chef_barcode_cache WHERE barcode = ?", (code,)).fetchone()
            if row is not None:
                return row
        except ValueError:
            pass
    clean_name = re.sub(r"\s+", " ", (item_name or "").strip()).lower()
    if clean_name:
        row = conn.execute(
            "SELECT * FROM chef_barcode_cache WHERE LOWER(item_name) = ? ORDER BY updated_at DESC LIMIT 1",
            (clean_name,),
        ).fetchone()
        if row is not None:
            return row
    return None


def lookup_pantry_nutrition(
    conn: sqlite3.Connection,
    *,
    item_name: str,
    barcode: str = "",
    force_remote: bool = False,
) -> Dict[str, Any]:
    """Lookup nutrition & suggested category for a pantry item (Cache -> OFF Barcode -> USDA FDC -> Local)."""
    clean_name = re.sub(r"\s+", " ", (item_name or "").strip())
    clean_bc = (barcode or "").strip()
    cache_row = _find_cache_row(conn, clean_name, clean_bc)

    if not clean_bc and cache_row is not None:
        clean_bc = str(cache_row["barcode"] or "")

    # 1. Reuse cached nutrition if already populated and not forcing remote
    if not force_remote and cache_row is not None and cache_row["calories"] is not None:
        tags: List[str] = []
        raw_cat = str(cache_row["category"] or "").strip()
        return {
            "serving_size": str(cache_row["serving_size"] or ""),
            "calories": _num(cache_row["calories"]),
            "protein_g": _num(cache_row["protein_g"]),
            "carbs_g": _num(cache_row["carbs_g"]),
            "fat_g": _num(cache_row["fat_g"]),
            "fiber_g": _num(cache_row["fiber_g"]),
            "sugar_g": _num(cache_row["sugar_g"]),
            "sodium_mg": _num(cache_row["sodium_mg"]),
            "nutrition_source": str(cache_row["nutrition_source"] or cache_row["source"] or ""),
            "category": raw_cat or classify_pantry_category(clean_name, tags=tags, aisle=str(cache_row["aisle"] or "")),
            "barcode": clean_bc,
        }

    # 2. If barcode is known, try Open Food Facts / UPCitemdb lookup
    if clean_bc:
        try:
            from .barcode import lookup_barcode_product

            bc_res = lookup_barcode_product(conn, clean_bc, force_refresh=force_remote)
            if bc_res.get("calories") is not None:
                return {
                    "serving_size": str(bc_res.get("serving_size") or ""),
                    "calories": _num(bc_res.get("calories")),
                    "protein_g": _num(bc_res.get("protein_g")),
                    "carbs_g": _num(bc_res.get("carbs_g")),
                    "fat_g": _num(bc_res.get("fat_g")),
                    "fiber_g": _num(bc_res.get("fiber_g")),
                    "sugar_g": _num(bc_res.get("sugar_g")),
                    "sodium_mg": _num(bc_res.get("sodium_mg")),
                    "nutrition_source": str(bc_res.get("nutrition_source") or bc_res.get("source") or "openfoodfacts"),
                    "category": str(bc_res.get("category") or "") or classify_pantry_category(clean_name),
                    "barcode": str(bc_res.get("barcode") or clean_bc),
                }
        except Exception:
            pass

    # 3. Try USDA FoodData Central text search
    usda = _fetch_usda_nutrition(clean_name)
    if usda is not None:
        cat_hint = usda.pop("category_hint", "")
        usda["category"] = classify_pantry_category(clean_name, tags=[cat_hint] if cat_hint else ())
        usda["barcode"] = clean_bc
        return usda

    # 4. Offline local nutrition table fallback
    local = _lookup_local_nutrition(clean_name)
    if local is not None:
        local["category"] = classify_pantry_category(clean_name)
        local["barcode"] = clean_bc
        return local

    out = empty_nutrition()
    out["category"] = classify_pantry_category(clean_name)
    out["barcode"] = clean_bc
    return out


def backfill_pantry_nutrition(
    conn: sqlite3.Connection,
    *,
    force: bool = False,
) -> Dict[str, Any]:
    if force:
        rows = conn.execute("SELECT * FROM chef_pantry_items ORDER BY id ASC").fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM chef_pantry_items WHERE calories IS NULL ORDER BY id ASC"
        ).fetchall()

    processed = 0
    updated = 0
    skipped = 0
    updated_items: List[Dict[str, Any]] = []

    for row in rows:
        processed += 1
        item_id = int(row["id"])
        item_name = str(row["item_name"] or "")
        bc = str(row["barcode"] or "")
        if not bc:
            crow = _find_cache_row(conn, item_name, "")
            if crow is not None:
                bc = str(crow["barcode"] or "")

        found = lookup_pantry_nutrition(conn, item_name=item_name, barcode=bc, force_remote=force)
        has_nut = found.get("calories") is not None
        cur_cat = str(row["category"] or "").strip()
        new_cat = str(found.get("category") or "").strip()
        patch: Dict[str, Any] = {}
        if bc and not row["barcode"]:
            patch["barcode"] = bc
        if (not cur_cat or cur_cat == "Other") and new_cat and new_cat != "Other":
            patch["category"] = new_cat
        elif not cur_cat:
            patch["category"] = classify_pantry_category(item_name, aisle=str(row["aisle"] or ""))
        if has_nut:
            for k in (
                "serving_size",
                "calories",
                "protein_g",
                "carbs_g",
                "fat_g",
                "fiber_g",
                "sugar_g",
                "sodium_mg",
                "nutrition_source",
            ):
                patch[k] = found.get(k)
        if patch:
            res = update_pantry_item(conn, item_id, patch)
            if res is not None:
                updated_items.append(res)
                updated += 1
        else:
            skipped += 1

    return {
        "processed": processed,
        "updated": updated,
        "skipped": skipped,
        "items": updated_items,
    }
