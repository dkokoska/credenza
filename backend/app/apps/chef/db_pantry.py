from datetime import date, datetime, timedelta, timezone
import re
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

def _cdb():
    mod = sys.modules.get("app.apps.chef.db")
    if mod is None:
        from . import db as mod  # type: ignore[no-redef]
    return mod


def normalize_barcode(raw: str) -> str:
    digits = re.sub(r"\D+", "", str(raw or "").strip())
    if not (6 <= len(digits) <= 14):
        raise ValueError("Barcode must contain 6 to 14 digits.")
    return digits


_UNIT_ALIAS_MAP = {
    "ounce": "oz",
    "ounces": "oz",
    "fl oz": "fl oz",
    "fl. oz": "fl oz",
    "fl oz.": "fl oz",
    "fluid ounce": "fl oz",
    "fluid ounces": "fl oz",
    "gram": "g",
    "grams": "g",
    "kilogram": "kg",
    "kilograms": "kg",
    "pound": "lb",
    "pounds": "lb",
    "lbs": "lb",
    "liter": "L",
    "liters": "L",
    "litre": "L",
    "litres": "L",
    "ml": "ml",
    "milliliter": "ml",
    "milliliters": "ml",
    "count": "ct",
    "ct": "ct",
    "pack": "pack",
    "packs": "pack",
    "cans": "can",
    "bottles": "bottle",
    "jars": "jar",
    "bags": "bag",
    "boxes": "box",
}


def parse_product_quantity(raw_qty: str) -> Tuple[Optional[float], str]:
    text = re.sub(r"\s+", " ", (raw_qty or "").strip())
    if not text:
        return 1.0, ""
    # Handle leading multipack like "4 x 150 g" -> extract first unit pair cleanly
    m = re.search(
        r"(\d+(?:\.\d+)?)\s*(fl\.?\s*oz\.?|fluid\s+ounces?|ounces?|oz\.?|pounds?|lbs?|grams?|g|kilograms?|kg|milliliters?|ml|liters?|litres?|l|count|ct|packs?|cans?|bottles?|jars?|bags?|boxes?)\b",
        text,
        flags=re.IGNORECASE,
    )
    if m:
        amt = float(m.group(1))
        raw_u = re.sub(r"\s+", " ", m.group(2).strip().lower()).rstrip(".")
        unit = _UNIT_ALIAS_MAP.get(raw_u, raw_u)
        return round(amt, 3), unit
    m_num = re.match(r"^\s*(\d+(?:\.\d+)?)\s*$", text)
    if m_num:
        return round(float(m_num.group(1)), 3), ""
    return 1.0, ""


def _opt_float(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    try:
        num = float(val)
        return round(num, 2) if num == num else None
    except (TypeError, ValueError):
        return None


def _row_to_barcode_cache(row: sqlite3.Row) -> Dict[str, Any]:
    keys = set(row.keys())
    return {
        "barcode": str(row["barcode"]),
        "item_name": str(row["item_name"]),
        "brand": str(row["brand"] or ""),
        "amount": float(row["amount"]) if row["amount"] is not None else 1.0,
        "unit": str(row["unit"] or ""),
        "aisle": str(row["aisle"] or "Other"),
        "category": str(row["category"] or "") if "category" in keys else "",
        "location": str(row["location"] or "Pantry"),
        "image_url": str(row["image_url"] or ""),
        "source": str(row["source"] or "manual"),
        "serving_size": str(row["serving_size"] or "") if "serving_size" in keys else "",
        "calories": _opt_float(row["calories"]) if "calories" in keys else None,
        "protein_g": _opt_float(row["protein_g"]) if "protein_g" in keys else None,
        "carbs_g": _opt_float(row["carbs_g"]) if "carbs_g" in keys else None,
        "fat_g": _opt_float(row["fat_g"]) if "fat_g" in keys else None,
        "fiber_g": _opt_float(row["fiber_g"]) if "fiber_g" in keys else None,
        "sugar_g": _opt_float(row["sugar_g"]) if "sugar_g" in keys else None,
        "sodium_mg": _opt_float(row["sodium_mg"]) if "sodium_mg" in keys else None,
        "nutrition_source": str(row["nutrition_source"] or "") if "nutrition_source" in keys else "",
        "updated_at": str(row["updated_at"]),
    }


def get_cached_barcode(conn: sqlite3.Connection, raw_barcode: str) -> Optional[Dict[str, Any]]:
    code = normalize_barcode(raw_barcode)
    row = conn.execute(
        "SELECT * FROM chef_barcode_cache WHERE barcode = ?",
        (code,),
    ).fetchone()
    return _row_to_barcode_cache(row) if row is not None else None


def upsert_cached_barcode(
    conn: sqlite3.Connection,
    *,
    barcode: str,
    item_name: str,
    brand: str = "",
    amount: Optional[float] = None,
    unit: str = "",
    aisle: Optional[str] = None,
    category: Optional[str] = None,
    location: Optional[str] = None,
    image_url: str = "",
    source: str = "manual",
    serving_size: str = "",
    calories: Optional[float] = None,
    protein_g: Optional[float] = None,
    carbs_g: Optional[float] = None,
    fat_g: Optional[float] = None,
    fiber_g: Optional[float] = None,
    sugar_g: Optional[float] = None,
    sodium_mg: Optional[float] = None,
    nutrition_source: str = "",
) -> Dict[str, Any]:
    code = normalize_barcode(barcode)
    clean_name = re.sub(r"\s+", " ", (item_name or "").strip())
    if not clean_name:
        raise ValueError("Item name is required to cache a barcode.")
    target_aisle = _cdb().classify_aisle(clean_name, aisle)
    target_cat = classify_pantry_category(clean_name, explicit_category=category, aisle=target_aisle)
    target_loc = (
        location.strip()
        if location and location.strip() in VALID_PANTRY_LOCATIONS
        else infer_pantry_location(clean_name, target_aisle)
    )
    now_iso = datetime.now(timezone.utc).isoformat()
    amt_val = round(float(amount), 3) if amount is not None else 1.0
    conn.execute(
        """
        INSERT INTO chef_barcode_cache (
            barcode, item_name, brand, amount, unit, aisle, category, location, image_url, source,
            serving_size, calories, protein_g, carbs_g, fat_g, fiber_g, sugar_g, sodium_mg, nutrition_source,
            updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(barcode) DO UPDATE SET
            item_name = excluded.item_name,
            brand = excluded.brand,
            amount = excluded.amount,
            unit = excluded.unit,
            aisle = excluded.aisle,
            category = CASE WHEN excluded.category != '' THEN excluded.category ELSE chef_barcode_cache.category END,
            location = excluded.location,
            image_url = CASE WHEN excluded.image_url != '' THEN excluded.image_url ELSE chef_barcode_cache.image_url END,
            source = excluded.source,
            serving_size = CASE WHEN excluded.serving_size != '' THEN excluded.serving_size ELSE chef_barcode_cache.serving_size END,
            calories = COALESCE(excluded.calories, chef_barcode_cache.calories),
            protein_g = COALESCE(excluded.protein_g, chef_barcode_cache.protein_g),
            carbs_g = COALESCE(excluded.carbs_g, chef_barcode_cache.carbs_g),
            fat_g = COALESCE(excluded.fat_g, chef_barcode_cache.fat_g),
            fiber_g = COALESCE(excluded.fiber_g, chef_barcode_cache.fiber_g),
            sugar_g = COALESCE(excluded.sugar_g, chef_barcode_cache.sugar_g),
            sodium_mg = COALESCE(excluded.sodium_mg, chef_barcode_cache.sodium_mg),
            nutrition_source = CASE WHEN excluded.nutrition_source != '' THEN excluded.nutrition_source ELSE chef_barcode_cache.nutrition_source END,
            updated_at = excluded.updated_at
        """,
        (
            code,
            clean_name,
            (brand or "").strip(),
            amt_val,
            (unit or "").strip(),
            target_aisle,
            target_cat,
            target_loc,
            (image_url or "").strip(),
            (source or "manual").strip(),
            (serving_size or "").strip(),
            _opt_float(calories),
            _opt_float(protein_g),
            _opt_float(carbs_g),
            _opt_float(fat_g),
            _opt_float(fiber_g),
            _opt_float(sugar_g),
            _opt_float(sodium_mg),
            (nutrition_source or "").strip(),
            now_iso,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM chef_barcode_cache WHERE barcode = ?", (code,)).fetchone()
    return _row_to_barcode_cache(row)  # type: ignore[arg-type]


VALID_PANTRY_LOCATIONS: List[str] = ["Fridge", "Freezer", "Pantry", "Spice Rack"]

VALID_PANTRY_CATEGORIES: List[str] = [
    "Proteins & Meat",
    "Produce",
    "Dairy & Eggs",
    "Canned & Jarred",
    "Sauces & Condiments",
    "Grains, Pasta & Rice",
    "Baking & Flours",
    "Spices & Oils",
    "Snacks & Sweets",
    "Beverages",
    "Frozen",
    "Other",
]

_PANTRY_CATEGORY_RULES: List[Tuple[str, Tuple[str, ...]]] = [
    (
        "Frozen",
        ("frozen", "ice cream", "sorbet", "gelato", "popsicle", "tater tot", "eggo", "freezer"),
    ),
    (
        "Sauces & Condiments",
        (
            "sauce", "enchilada", "salsa", "ketchup", "mustard", "mayo", "mayonnaise", "dressing",
            "marinade", "pesto", "broth", "stock", "vinegar", "soy sauce", "tamari", "fish sauce",
            "worcestershire", "hot sauce", "sriracha", "miso", "tahini", "paste", "glaze", "syrup",
            "jam", "jelly", "preserves", "honey", "peanut butter", "almond butter", "relish",
            "chutney", "bbq", "teriyaki", "alfredo", "marinara", "gravy", "vinaigrette", "hoisin",
            "oyster sauce", "ponzu", "gochujang", "harissa", "chimichurri",
        ),
    ),
    (
        "Spices & Oils",
        (
            "olive oil", "vegetable oil", "canola oil", "avocado oil", "sesame oil", "coconut oil",
            "sunflower oil", "grapeseed oil", "cooking spray", "kosher salt", "sea salt", "salt",
            "black pepper", "peppercorn", "paprika", "cumin", "oregano", "turmeric", "cinnamon",
            "nutmeg", "chili powder", "garlic powder", "onion powder", "cayenne", "curry powder",
            "seasoning", "spice", "rub", "coriander", "cardamom", "clove", "allspice", "dried ",
            "red pepper flakes",
        ),
    ),
    (
        "Canned & Jarred",
        (
            "canned", "jarred", "del monte", "progresso", "campbell", "soup", "chili", "beans",
            "black bean", "kidney bean", "pinto bean", "white bean", "cannellini", "chickpea",
            "garbanzo", "diced tomato", "crushed tomato", "whole tomato", "stewed tomato",
            "white corn", "sweet corn", "cream corn", "pickle", "olive", "caper", "artichoke",
            "hearts of palm", "canned tuna", "sardine", "coconut milk", "evaporated milk",
            "condensed milk", "broth", "bouillon",
        ),
    ),
    (
        "Baking & Flours",
        (
            "flour", "sugar", "baking powder", "baking soda", "yeast", "cornstarch", "cocoa",
            "chocolate chip", "vanilla extract", "molasses", "breadcrumb", "panko", "pie crust",
            "cake mix", "brownie mix", "pancake mix", "shortening", "powdered sugar", "brown sugar",
            "gelatin",
        ),
    ),
    (
        "Grains, Pasta & Rice",
        (
            "pasta", "spaghetti", "penne", "rigatoni", "bucatini", "fettuccine", "linguine",
            "macaroni", "noodle", "ramen", "udon", "soba", "rice", "quinoa", "couscous", "farro",
            "barley", "oats", "oatmeal", "cereal", "granola", "bread", "tortilla", "bagel", "bun",
            "roll", "pita", "naan", "baguette", "sourdough", "gnocchi", "polenta", "grits", "lentil",
        ),
    ),
    (
        "Snacks & Sweets",
        (
            "chip", "cracker", "pretzel", "popcorn", "almond", "cashew", "walnut", "pecan",
            "peanut", "pistachio", "trail mix", "cookie", "candy", "chocolate", "protein bar",
            "granola bar", "jerky", "dried fruit", "raisin", "gummy", "biscuit", "brownie",
        ),
    ),
    (
        "Beverages",
        (
            "water", "sparkling", "soda", "juice", "coffee", "espresso", "tea", "matcha",
            "kombucha", "beer", "wine", "seltzer", "lemonade", "energy drink", "almond milk",
            "oat milk", "soy milk", "cola", "cider", "cold brew",
        ),
    ),
    (
        "Proteins & Meat",
        (
            "chicken", "beef", "steak", "short rib", "ribeye", "sirloin", "tenderloin", "pork",
            "bacon", "pancetta", "prosciutto", "sausage", "chorizo", "lamb", "turkey", "duck",
            "salmon", "shrimp", "prawn", "cod", "halibut", "scallop", "tuna", "crab", "lobster",
            "tilapia", "mussel", "clam", "anchov", "brisket", "tofu", "tempeh", "edamame",
            "ground chuck", "meatball", "ham",
        ),
    ),
    (
        "Dairy & Eggs",
        (
            "butter", "ghee", "heavy cream", "whipping cream", "cream cheese", "sour cream",
            "half and half", "creme fraiche", "milk", "buttermilk", "yogurt", "cheese", "parmesan",
            "parmigiano", "pecorino", "mozzarella", "cheddar", "gruyere", "feta", "ricotta",
            "mascarpone", "egg", "eggs",
        ),
    ),
    (
        "Produce",
        (
            "onion", "shallot", "garlic", "scallion", "green onion", "chive", "leek", "carrot",
            "celery", "potato", "sweet potato", "tomato", "broccoli", "broccolini", "cauliflower",
            "spinach", "kale", "arugula", "lettuce", "cabbage", "mushroom", "bell pepper",
            "jalapeno", "zucchini", "squash", "eggplant", "asparagus", "green bean", "avocado",
            "lemon", "lime", "orange", "apple", "banana", "berry", "strawberry", "blueberry",
            "raspberry", "ginger", "parsley", "cilantro", "basil", "thyme", "rosemary", "sage",
            "dill", "mint", "tarragon", "corn", "pea", "radish", "cucumber", "fennel", "grape",
            "mango", "pineapple", "peach", "pear",
        ),
    ),
]

_PANTRY_AISLE_TO_CAT: Dict[str, str] = {
    "Meat & Seafood": "Proteins & Meat",
    "Produce": "Produce",
    "Dairy & Eggs": "Dairy & Eggs",
    "Bakery": "Grains, Pasta & Rice",
    "Pantry & Dry Goods": "Grains, Pasta & Rice",
    "Spices & Oils": "Spices & Oils",
    "Frozen": "Frozen",
}


def classify_pantry_category(
    item_name: str,
    explicit_category: Optional[str] = None,
    tags: Optional[Sequence[str]] = None,
    aisle: str = "",
) -> str:
    clean_exp = (explicit_category or "").strip()
    if clean_exp:
        low_exp = clean_exp.lower()
        for valid in VALID_PANTRY_CATEGORIES:
            if valid.lower() == low_exp:
                return valid

    name_low = f" {re.sub(r'[^a-z0-9 ]+', ' ', (item_name or '').lower())} "
    for cat, phrases in _PANTRY_CATEGORY_RULES:
        for ph in phrases:
            if ph.endswith(" "):
                if ph in name_low:
                    return cat
            elif re.search(rf"\b{re.escape(ph.strip())}s?\b", name_low):
                return cat

    if tags:
        tag_blob = " " + " ".join(re.sub(r"[^a-z0-9 ]+", " ", str(t).lower()) for t in tags) + " "
        for cat, phrases in _PANTRY_CATEGORY_RULES:
            for ph in phrases:
                if len(ph.strip()) >= 4 and re.search(rf"\b{re.escape(ph.strip())}s?\b", tag_blob):
                    return cat

    clean_aisle = (aisle or "").strip()
    if clean_aisle in _PANTRY_AISLE_TO_CAT:
        return _PANTRY_AISLE_TO_CAT[clean_aisle]
    return "Other"


def infer_pantry_location(item_name: str, aisle: str) -> str:
    clean_aisle = (aisle or "").strip() or _cdb().classify_aisle(item_name)
    if clean_aisle in ("Meat & Seafood", "Produce", "Dairy & Eggs"):
        return "Fridge"
    if clean_aisle == "Frozen":
        return "Freezer"
    if clean_aisle == "Spices & Oils":
        return "Spice Rack"
    return "Pantry"


def infer_default_expiry_date(
    aisle: str,
    location: str,
    base_date: Optional[date] = None,
) -> str:
    if location != "Fridge":
        return ""
    ref = base_date or datetime.now(timezone.utc).date()
    days_map = {
        "Meat & Seafood": 3,
        "Bakery": 4,
        "Produce": 6,
        "Dairy & Eggs": 10,
    }
    days = days_map.get(aisle)
    if not days:
        return ""
    return (ref + timedelta(days=days)).isoformat()


def _compute_expiry_meta(expires_on: str) -> Tuple[Optional[int], str]:
    clean = (expires_on or "").strip()
    if not clean:
        return None, "none"
    try:
        exp_date = date.fromisoformat(clean[:10])
    except ValueError:
        return None, "none"
    today = datetime.now(timezone.utc).date()
    delta = (exp_date - today).days
    if delta < 0:
        return delta, "expired"
    if delta <= 3:
        return delta, "soon"
    return delta, "fresh"


def _row_to_pantry_item(row: sqlite3.Row) -> Dict[str, Any]:
    keys = set(row.keys())
    exp_str = str(row["expires_on"] or "").strip()
    days_left, exp_status = _compute_expiry_meta(exp_str)
    item_name = str(row["item_name"])
    aisle_val = str(row["aisle"] or "Other")
    raw_cat = str(row["category"] or "").strip() if "category" in keys else ""
    cat_val = raw_cat if raw_cat in VALID_PANTRY_CATEGORIES else classify_pantry_category(item_name, aisle=aisle_val)
    return {
        "id": int(row["id"]),
        "item_name": item_name,
        "amount": float(row["amount"]) if row["amount"] is not None else None,
        "unit": str(row["unit"] or ""),
        "location": str(row["location"] or "Fridge"),
        "aisle": aisle_val,
        "category": cat_val,
        "barcode": str(row["barcode"] or "") if "barcode" in keys else "",
        "serving_size": str(row["serving_size"] or "") if "serving_size" in keys else "",
        "calories": _opt_float(row["calories"]) if "calories" in keys else None,
        "protein_g": _opt_float(row["protein_g"]) if "protein_g" in keys else None,
        "carbs_g": _opt_float(row["carbs_g"]) if "carbs_g" in keys else None,
        "fat_g": _opt_float(row["fat_g"]) if "fat_g" in keys else None,
        "fiber_g": _opt_float(row["fiber_g"]) if "fiber_g" in keys else None,
        "sugar_g": _opt_float(row["sugar_g"]) if "sugar_g" in keys else None,
        "sodium_mg": _opt_float(row["sodium_mg"]) if "sodium_mg" in keys else None,
        "nutrition_source": str(row["nutrition_source"] or "") if "nutrition_source" in keys else "",
        "canonical_ingredient": str(row["canonical_ingredient"] or "") if "canonical_ingredient" in keys else "",
        "is_cooking_ingredient": bool(row["is_cooking_ingredient"]) if ("is_cooking_ingredient" in keys and row["is_cooking_ingredient"] is not None) else True,
        "expires_on": exp_str,
        "days_until_expiry": days_left,
        "expiry_status": exp_status,
        "notes": str(row["notes"] or ""),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def list_pantry_items(
    conn: sqlite3.Connection,
    *,
    location: str = "all",
    category: str = "all",
    expiring_within_days: Optional[int] = None,
) -> List[Dict[str, Any]]:
    sql = "SELECT * FROM chef_pantry_items"
    clauses: List[str] = []
    params: List[Any] = []
    clean_loc = (location or "all").strip()
    if clean_loc and clean_loc.lower() != "all":
        clauses.append("LOWER(location) = LOWER(?)")
        params.append(clean_loc)
    clean_cat = (category or "all").strip()
    if clean_cat and clean_cat.lower() != "all":
        clauses.append("LOWER(category) = LOWER(?)")
        params.append(clean_cat)
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY CASE WHEN expires_on = '' THEN 1 ELSE 0 END, expires_on ASC, location ASC, item_name ASC"
    rows = conn.execute(sql, tuple(params)).fetchall()
    items = [_row_to_pantry_item(r) for r in rows]
    if expiring_within_days is not None:
        cutoff = int(expiring_within_days)
        items = [
            it
            for it in items
            if it["days_until_expiry"] is not None and it["days_until_expiry"] <= cutoff
        ]
    return items


def add_or_merge_pantry_item(
    conn: sqlite3.Connection,
    *,
    item_name: str,
    amount: Optional[float] = None,
    unit: str = "",
    location: Optional[str] = None,
    aisle: Optional[str] = None,
    category: Optional[str] = None,
    barcode: str = "",
    serving_size: str = "",
    calories: Optional[float] = None,
    protein_g: Optional[float] = None,
    carbs_g: Optional[float] = None,
    fat_g: Optional[float] = None,
    fiber_g: Optional[float] = None,
    sugar_g: Optional[float] = None,
    sodium_mg: Optional[float] = None,
    nutrition_source: str = "",
    canonical_ingredient: Optional[str] = None,
    is_cooking_ingredient: Optional[bool] = None,
    expires_on: Optional[str] = None,
    notes: str = "",
) -> Dict[str, Any]:
    from .pantry_matching import normalize_pantry_item

    clean_name = re.sub(r"\s+", " ", (item_name or "").strip())
    if not clean_name:
        raise ValueError("Pantry item name is required.")
    norm_name, norm_unit = _cdb()._normalize_item_key(clean_name, unit)
    target_aisle = _cdb().classify_aisle(clean_name, aisle)
    target_cat = classify_pantry_category(clean_name, explicit_category=category, aisle=target_aisle)
    auto_canon, auto_is_cook = normalize_pantry_item(clean_name, target_cat)
    final_canon = (
        canonical_ingredient.strip().lower()
        if canonical_ingredient is not None and canonical_ingredient.strip()
        else auto_canon
    )
    final_is_cook = bool(is_cooking_ingredient) if is_cooking_ingredient is not None else bool(auto_is_cook)
    target_loc = (
        location.strip()
        if location and location.strip() in VALID_PANTRY_LOCATIONS
        else infer_pantry_location(clean_name, target_aisle)
    )
    exp_val = (
        expires_on.strip()
        if expires_on is not None
        else infer_default_expiry_date(target_aisle, target_loc)
    )
    now_iso = datetime.now(timezone.utc).isoformat()
    clean_bc = (barcode or "").strip()

    existing_rows = conn.execute(
        "SELECT * FROM chef_pantry_items WHERE LOWER(location) = LOWER(?)",
        (target_loc,),
    ).fetchall()
    for row in existing_rows:
        r_name, r_unit = _cdb()._normalize_item_key(row["item_name"], row["unit"])
        if r_name == norm_name and r_unit == norm_unit:
            existing_amt = float(row["amount"]) if row["amount"] is not None else None
            if existing_amt is not None and amount is not None:
                new_amt: Optional[float] = round(existing_amt + float(amount), 3)
            elif amount is not None:
                new_amt = round(float(amount), 3)
            else:
                new_amt = existing_amt
            next_exp = exp_val if exp_val else str(row["expires_on"] or "")
            merged_notes = str(row["notes"] or "").strip()
            if notes.strip() and notes.strip() not in merged_notes:
                merged_notes = f"{merged_notes}; {notes.strip()}".strip("; ")
            next_cat = target_cat if (category and category.strip()) else (str(row["category"] or "").strip() or target_cat)
            next_bc = clean_bc or str(row["barcode"] or "")
            next_srv = (serving_size or "").strip() or str(row["serving_size"] or "")
            next_cal = _opt_float(calories) if calories is not None else _opt_float(row["calories"])
            next_pro = _opt_float(protein_g) if protein_g is not None else _opt_float(row["protein_g"])
            next_carb = _opt_float(carbs_g) if carbs_g is not None else _opt_float(row["carbs_g"])
            next_fat = _opt_float(fat_g) if fat_g is not None else _opt_float(row["fat_g"])
            next_fib = _opt_float(fiber_g) if fiber_g is not None else _opt_float(row["fiber_g"])
            next_sug = _opt_float(sugar_g) if sugar_g is not None else _opt_float(row["sugar_g"])
            next_sod = _opt_float(sodium_mg) if sodium_mg is not None else _opt_float(row["sodium_mg"])
            next_nsrc = (nutrition_source or "").strip() or str(row["nutrition_source"] or "")
            next_canon = (
                canonical_ingredient.strip().lower()
                if canonical_ingredient is not None and canonical_ingredient.strip()
                else (str(row["canonical_ingredient"] or "").strip() or final_canon)
            )
            next_is_cook = (
                1 if bool(is_cooking_ingredient) else 0
                if is_cooking_ingredient is not None
                else (int(row["is_cooking_ingredient"]) if row["is_cooking_ingredient"] is not None else (1 if final_is_cook else 0))
            )
            conn.execute(
                """
                UPDATE chef_pantry_items
                SET amount = ?, expires_on = ?, notes = ?, category = ?, barcode = ?,
                    serving_size = ?, calories = ?, protein_g = ?, carbs_g = ?, fat_g = ?,
                    fiber_g = ?, sugar_g = ?, sodium_mg = ?, nutrition_source = ?,
                    canonical_ingredient = ?, is_cooking_ingredient = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    new_amt,
                    next_exp,
                    merged_notes,
                    next_cat,
                    next_bc,
                    next_srv,
                    next_cal,
                    next_pro,
                    next_carb,
                    next_fat,
                    next_fib,
                    next_sug,
                    next_sod,
                    next_nsrc,
                    next_canon,
                    next_is_cook,
                    now_iso,
                    row["id"],
                ),
            )
            conn.commit()
            updated = conn.execute(
                "SELECT * FROM chef_pantry_items WHERE id = ?", (row["id"],)
            ).fetchone()
            return _row_to_pantry_item(updated)  # type: ignore[arg-type]

    amt_val = round(float(amount), 3) if amount is not None else None
    cur = conn.execute(
        """
        INSERT INTO chef_pantry_items (
            item_name, amount, unit, location, aisle, category, barcode,
            serving_size, calories, protein_g, carbs_g, fat_g, fiber_g, sugar_g, sodium_mg, nutrition_source,
            canonical_ingredient, is_cooking_ingredient,
            expires_on, notes, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            clean_name,
            amt_val,
            norm_unit,
            target_loc,
            target_aisle,
            target_cat,
            clean_bc,
            (serving_size or "").strip(),
            _opt_float(calories),
            _opt_float(protein_g),
            _opt_float(carbs_g),
            _opt_float(fat_g),
            _opt_float(fiber_g),
            _opt_float(sugar_g),
            _opt_float(sodium_mg),
            (nutrition_source or "").strip(),
            final_canon,
            1 if final_is_cook else 0,
            exp_val,
            notes.strip(),
            now_iso,
            now_iso,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM chef_pantry_items WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _row_to_pantry_item(row)  # type: ignore[arg-type]


_NUTRITION_FIELDS = ("calories", "protein_g", "carbs_g", "fat_g", "fiber_g", "sugar_g", "sodium_mg")


def update_pantry_item(
    conn: sqlite3.Connection,
    item_id: int,
    updates: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM chef_pantry_items WHERE id = ?", (item_id,)).fetchone()
    if row is None:
        return None
    merged = dict(row)
    macro_edited = False
    for k, v in updates.items():
        if k in _NUTRITION_FIELDS or k == "serving_size":
            if k in updates:
                merged[k] = v
                if k in _NUTRITION_FIELDS:
                    macro_edited = True
        elif v is not None:
            merged[k] = v
    now_iso = datetime.now(timezone.utc).isoformat()
    clean_name = str(merged.get("item_name") or "").strip() or str(row["item_name"])
    target_aisle = _cdb().classify_aisle(clean_name, str(merged.get("aisle") or row["aisle"] or "Other"))
    raw_cat = str(merged.get("category") or "").strip()
    target_cat = classify_pantry_category(clean_name, explicit_category=raw_cat or None, aisle=target_aisle)
    raw_loc = str(merged.get("location") or row["location"] or "Fridge").strip()
    target_loc = raw_loc if raw_loc in VALID_PANTRY_LOCATIONS else infer_pantry_location(clean_name, target_aisle)
    if macro_edited and "nutrition_source" not in updates:
        merged["nutrition_source"] = "manual"
    from .pantry_matching import normalize_pantry_item

    auto_canon, auto_is_cook = normalize_pantry_item(clean_name, target_cat)
    if "canonical_ingredient" in updates and updates["canonical_ingredient"] is not None:
        final_canon = str(updates["canonical_ingredient"]).strip().lower()
    elif "item_name" in updates and clean_name != str(row["item_name"]):
        final_canon = auto_canon
    else:
        final_canon = str(merged.get("canonical_ingredient") or "").strip().lower() or auto_canon

    if "is_cooking_ingredient" in updates and updates["is_cooking_ingredient"] is not None:
        final_is_cook = 1 if bool(updates["is_cooking_ingredient"]) else 0
    elif "item_name" in updates and clean_name != str(row["item_name"]):
        final_is_cook = 1 if auto_is_cook else 0
    else:
        raw_ic = merged.get("is_cooking_ingredient")
        final_is_cook = (1 if bool(raw_ic) else 0) if raw_ic is not None else (1 if auto_is_cook else 0)

    conn.execute(
        """
        UPDATE chef_pantry_items
        SET item_name = ?, amount = ?, unit = ?, location = ?, aisle = ?, category = ?, barcode = ?,
            serving_size = ?, calories = ?, protein_g = ?, carbs_g = ?, fat_g = ?,
            fiber_g = ?, sugar_g = ?, sodium_mg = ?, nutrition_source = ?,
            canonical_ingredient = ?, is_cooking_ingredient = ?,
            expires_on = ?, notes = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            clean_name,
            float(merged["amount"]) if merged.get("amount") is not None else None,
            str(merged.get("unit") or "").strip(),
            target_loc,
            target_aisle,
            target_cat,
            str(merged.get("barcode") or "").strip(),
            str(merged.get("serving_size") or "").strip(),
            _opt_float(merged.get("calories")),
            _opt_float(merged.get("protein_g")),
            _opt_float(merged.get("carbs_g")),
            _opt_float(merged.get("fat_g")),
            _opt_float(merged.get("fiber_g")),
            _opt_float(merged.get("sugar_g")),
            _opt_float(merged.get("sodium_mg")),
            str(merged.get("nutrition_source") or "").strip(),
            final_canon,
            final_is_cook,
            str(merged.get("expires_on") or "").strip(),
            str(merged.get("notes") or "").strip(),
            now_iso,
            item_id,
        ),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM chef_pantry_items WHERE id = ?", (item_id,)).fetchone()
    return _row_to_pantry_item(updated)  # type: ignore[arg-type]


def normalize_all_pantry_items(conn: sqlite3.Connection, *, force: bool = False) -> Dict[str, Any]:
    """Normalize pantry items to canonical cooking ingredient names and ready-to-eat flags."""
    from .pantry_matching import normalize_pantry_item

    rows = conn.execute(
        "SELECT id, item_name, category, canonical_ingredient, is_cooking_ingredient FROM chef_pantry_items"
    ).fetchall()
    processed = 0
    updated = 0
    now_iso = datetime.now(timezone.utc).isoformat()
    for row in rows:
        processed += 1
        cur_canon = str(row["canonical_ingredient"] or "").strip()
        if cur_canon and not force:
            continue
        new_canon, new_is_cook = normalize_pantry_item(
            str(row["item_name"] or ""),
            str(row["category"] or ""),
        )
        new_ic_int = 1 if new_is_cook else 0
        if new_canon != cur_canon or new_ic_int != int(row["is_cooking_ingredient"] if row["is_cooking_ingredient"] is not None else 1):
            conn.execute(
                "UPDATE chef_pantry_items SET canonical_ingredient = ?, is_cooking_ingredient = ?, updated_at = ? WHERE id = ?",
                (new_canon, new_ic_int, now_iso, int(row["id"])),
            )
            updated += 1
    conn.commit()
    items = list_pantry_items(conn)
    cooking_count = sum(1 for it in items if it.get("is_cooking_ingredient", True))
    excluded_count = len(items) - cooking_count
    return {
        "processed": processed,
        "updated": updated,
        "cooking_count": cooking_count,
        "excluded_count": excluded_count,
        "items": items,
    }


def delete_pantry_item(conn: sqlite3.Connection, item_id: int) -> bool:
    cur = conn.execute("DELETE FROM chef_pantry_items WHERE id = ?", (item_id,))
    conn.commit()
    return cur.rowcount > 0


def move_checked_groceries_to_pantry(conn: sqlite3.Connection) -> Dict[str, Any]:
    checked_rows = conn.execute(
        "SELECT * FROM chef_grocery_items WHERE checked = 1 ORDER BY id ASC"
    ).fetchall()
    moved_count = 0
    for r in checked_rows:
        add_or_merge_pantry_item(
            conn,
            item_name=str(r["item_name"]),
            amount=float(r["amount"]) if r["amount"] is not None else None,
            unit=str(r["unit"] or ""),
            aisle=str(r["aisle"] or "Other"),
            notes=str(r["notes"] or ""),
        )
        moved_count += 1
    if moved_count > 0:
        conn.execute("DELETE FROM chef_grocery_items WHERE checked = 1")
        conn.commit()
    return {
        "moved_count": moved_count,
        "pantry_items": list_pantry_items(conn),
        "grocery_items": _cdb().list_grocery_items(conn),
    }


_PREP_STOPWORDS = frozenset(
    {
        "fresh",
        "chopped",
        "finely",
        "roughly",
        "minced",
        "diced",
        "sliced",
        "grated",
        "shredded",
        "crushed",
        "boneless",
        "skinless",
        "large",
        "medium",
        "small",
        "extra",
        "virgin",
        "organic",
        "raw",
        "whole",
    }
)
_MICRO_STAPLES = frozenset({"salt", "kosher salt", "sea salt", "water", "black pepper", "pepper"})


def _clean_ingredient_tokens(raw: str) -> List[str]:
    words = re.findall(r"[a-z0-9]+", (raw or "").lower())
    return [w.rstrip("s") if len(w) > 3 and not w.endswith("ss") else w for w in words if w not in _PREP_STOPWORDS]


def deduct_recipe_from_pantry(
    conn: sqlite3.Connection,
    recipe_id: int,
    *,
    servings: Optional[int] = None,
    log_cook: bool = True,
) -> Dict[str, Any]:
    """Match recipe ingredients against Pantry & Fridge items, deduct used amounts, and log cook."""
    recipe = _cdb().get_recipe(conn, recipe_id)
    if recipe is None:
        raise ValueError(f"Recipe #{recipe_id} not found")

    base_servings = max(1, int(recipe.get("servings") or 4))
    target_servings = max(1, int(servings or base_servings))
    scale = target_servings / float(base_servings)

    from .pantry_matching import is_micro_deduct_staple, match_ingredient_against_pantry

    pantry_rows = [p for p in list_pantry_items(conn) if p.get("is_cooking_ingredient", True)]
    updated_items: List[Dict[str, Any]] = []
    removed_items: List[Dict[str, Any]] = []
    matched_count = 0
    unmatched_count = 0
    consumed_pantry_ids: set[int] = set()
    now_iso = datetime.now(timezone.utc).isoformat()

    for ing in recipe.get("ingredients") or []:
        if not isinstance(ing, dict):
            continue
        ing_raw = str(ing.get("item") or "").strip()
        if not ing_raw:
            continue
        norm_ing, norm_ing_unit = _cdb()._normalize_item_key(ing_raw, str(ing.get("unit") or ""))
        if norm_ing in _MICRO_STAPLES or is_micro_deduct_staple(ing_raw):
            continue

        available = [p for p in pantry_rows if int(p["id"]) not in consumed_pantry_ids]
        status, best_p = match_ingredient_against_pantry(
            ing_raw,
            pantry_entries=available,
            use_pantry=True,
            include_staples=False,
        )
        if status != "pantry" or best_p is None:
            unmatched_count += 1
            continue

        pid = int(best_p["id"])
        consumed_pantry_ids.add(pid)
        matched_count += 1

        p_amt = best_p.get("amount")
        _, norm_p_unit = _cdb()._normalize_item_key(str(best_p.get("item_name") or ""), str(best_p.get("unit") or ""))
        ing_amt = ing.get("amount")
        scaled_used = float(ing_amt) * scale if ing_amt is not None else None

        units_match = (norm_ing_unit == norm_p_unit) or (not norm_ing_unit) or (not norm_p_unit)
        if p_amt is not None and scaled_used is not None and units_match:
            rem = float(p_amt) - scaled_used
        elif p_amt is not None and float(p_amt) > 1.0:
            rem = float(p_amt) - 1.0
        else:
            rem = 0.0

        if rem <= 0.01:
            conn.execute("DELETE FROM chef_pantry_items WHERE id = ?", (pid,))
            removed_items.append({"id": pid, "item_name": str(best_p["item_name"]), "used": scaled_used})
        else:
            new_amt = round(rem, 3)
            conn.execute(
                "UPDATE chef_pantry_items SET amount = ?, updated_at = ? WHERE id = ?",
                (new_amt, now_iso, pid),
            )
            updated_items.append(
                {
                    "id": pid,
                    "item_name": str(best_p["item_name"]),
                    "previous_amount": p_amt,
                    "new_amount": new_amt,
                    "unit": str(best_p.get("unit") or ""),
                }
            )

    conn.commit()
    cook_log_id: Optional[int] = None
    if log_cook:
        log_row = _cdb().add_cook_log(
            conn,
            recipe_id,
            notes=f"Cooked {target_servings} serving(s) from Cook Mode ({matched_count} pantry item(s) synced)",
        )
        if log_row:
            cook_log_id = int(log_row["id"])

    remaining_cnt = int(conn.execute("SELECT COUNT(*) FROM chef_pantry_items").fetchone()[0] or 0)
    return {
        "recipe_id": recipe_id,
        "recipe_title": str(recipe.get("title") or ""),
        "servings": target_servings,
        "matched_count": matched_count,
        "updated_items": updated_items,
        "removed_items": removed_items,
        "unmatched_count": unmatched_count,
        "cook_log_id": cook_log_id,
        "remaining_pantry_count": remaining_cnt,
    }
