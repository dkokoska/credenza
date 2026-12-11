from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from ...core.database import get_connection

CHEF_DB_PATH = Path(__file__).resolve().parent.parent.parent.parent / "chef.db"
CHEF_MEDIA_DIR = Path(__file__).resolve().parent.parent.parent.parent / "chef_media"

_LOCAL_MEDIA_PREFIX = "/api/chef/media/"
_SAFE_MEDIA_FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_IMAGE_EXTS: set[str] = {".webp", ".jpg", ".jpeg", ".png"}

_CHEF_SCHEMA_LOCK = threading.Lock()
_CHEF_INITIALIZED_PATHS: set[str] = set()

VALID_AISLES: List[str] = [
    "Produce",
    "Meat & Seafood",
    "Dairy & Eggs",
    "Bakery",
    "Pantry & Dry Goods",
    "Spices & Oils",
    "Frozen",
    "Other",
]

DEFAULT_EQUIPMENT: List[str] = [
    "Gas / Induction Range",
    "Convection Oven",
    "Cast Iron Skillet",
    "Enameled Dutch Oven",
    "Stainless Sauté Pan",
    "Half-Sheet Pans",
    "Stand Mixer",
    "Food Processor",
    "High-Speed Blender",
    "Instant-Read Thermometer",
    "Chef's Knives",
]

DEFAULT_PANTRY_STAPLES: List[str] = [
    "kosher salt",
    "salt",
    "black pepper",
    "olive oil",
    "vegetable oil",
    "unsalted butter",
    "butter",
    "garlic",
    "yellow onion",
    "all-purpose flour",
    "sugar",
    "soy sauce",
    "dijon mustard",
    "chicken stock",
    "parmigiano-reggiano",
    "eggs",
    "lemon",
    "red pepper flakes",
    "dried oregano",
    "paprika",
]

DEFAULT_QUICK_ADD_INGREDIENTS: List[str] = [
    "chicken thighs",
    "salmon",
    "shrimp",
    "beef short ribs",
    "garlic",
    "shallots",
    "lemon",
    "butter",
    "parmesan",
    "pasta",
    "heavy cream",
    "white wine",
    "broccolini",
    "mushrooms",
    "spinach",
]

_AISLE_KEYWORDS: List[Tuple[str, Tuple[str, ...]]] = [
    (
        "Meat & Seafood",
        (
            "chicken", "beef", "steak", "short rib", "ribeye", "sirloin", "tenderloin",
            "pork", "bacon", "pancetta", "prosciutto", "sausage", "lamb", "turkey",
            "duck", "salmon", "shrimp", "prawn", "cod", "halibut", "scallop", "tuna",
            "crab", "lobster", "anchov", "ground chuck", "brisket", "chop", "thigh",
            "breast", "fillet",
        ),
    ),
    (
        "Produce",
        (
            "onion", "shallot", "garlic", "scallion", "green onion", "chive", "leek",
            "carrot", "celery", "potato", "sweet potato", "tomato", "broccoli",
            "broccolini", "cauliflower", "spinach", "kale", "arugula", "lettuce",
            "cabbage", "mushroom", "pepper", "jalapeno", "zucchini", "squash",
            "eggplant", "asparagus", "green bean", "avocado", "lemon", "lime",
            "orange", "apple", "berry", "ginger", "parsley", "cilantro", "basil",
            "thyme", "rosemary", "sage", "dill", "mint", "tarragon", "corn", "pea",
            "radish", "cucumber", "fennel",
        ),
    ),
    (
        "Dairy & Eggs",
        (
            "butter", "cream", "heavy cream", "half and half", "milk", "buttermilk",
            "yogurt", "sour cream", "creme fraiche", "cheese", "parmesan",
            "parmigiano", "pecorino", "mozzarella", "cheddar", "gruyere", "feta",
            "ricotta", "goat cheese", "mascarpone", "egg",
        ),
    ),
    (
        "Bakery",
        (
            "bread", "baguette", "sourdough", "brioche", "ciabatta", "roll",
            "bun", "tortilla", "pita", "naan", "croissant", "focaccia", "breadcrumbs",
            "panko",
        ),
    ),
    (
        "Frozen",
        (
            "frozen", "ice cream", "sorbet", "puff pastry", "edamame",
        ),
    ),
    (
        "Spices & Oils",
        (
            "olive oil", "avocado oil", "vegetable oil", "canola oil", "sesame oil",
            "oil", "vinegar", "salt", "kosher salt", "peppercorn", "black pepper",
            "paprika", "cumin", "coriander", "oregano", "chili flake", "red pepper",
            "cayenne", "turmeric", "cinnamon", "nutmeg", "clove", "bay leaf",
            "garlic powder", "onion powder", "seasoning", "curry", "cardamom",
            "mustard seed", "calabrian chili", "mirin", "soy sauce", "tamari",
            "fish sauce", "worcestershire", "dijon", "miso", "hot sauce", "honey",
            "maple syrup", "vanilla",
        ),
    ),
    (
        "Pantry & Dry Goods",
        (
            "pasta", "spaghetti", "bucatini", "pappardelle", "rigatoni", "penne",
            "noodle", "rice", "risotto", "arborio", "farro", "quinoa", "flour",
            "sugar", "brown sugar", "powdered sugar", "cornstarch", "baking powder",
            "baking soda", "yeast", "broth", "stock", "tomato paste", "crushed tomato",
            "diced tomato", "san marzano", "coconut milk", "bean", "chickpea", "lentil",
            "oat", "nut", "almond", "walnut", "pecan", "pine nut", "sesame seed",
            "wine", "cabernet", "sauvignon", "sherry", "cognac", "brandy", "chocolate",
            "caper", "olive",
        ),
    ),
]

_AISLE_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    (
        aisle,
        re.compile(r"\b(?:" + "|".join(re.escape(kw) for kw in keywords) + r")", re.IGNORECASE),
    )
    for aisle, keywords in _AISLE_KEYWORDS
]

_DURATION_PART_RE = re.compile(
    r"(?:(\d+(?:\.\d+)?)\s*(?:-|to|–)?\s*)?(\d+(?:\.\d+)?)\s*"
    r"(hours?|hrs?|hr|minutes?|mins?|min|seconds?|secs?|sec)\b",
    re.IGNORECASE,
)


def classify_aisle(item_name: str, existing_aisle: Optional[str] = None) -> str:
    if existing_aisle and existing_aisle in VALID_AISLES and existing_aisle != "Other":
        return existing_aisle
    low = (item_name or "").strip().lower()
    if not low:
        return "Other"
    for aisle, pat in _AISLE_PATTERNS:
        if pat.search(low):
            return aisle
    return "Other"


def parse_step_duration_seconds(text: str) -> Optional[int]:
    """Extract primary cooking timer duration in seconds from an instruction step."""
    if not text or not text.strip():
        return None
    matches = list(_DURATION_PART_RE.finditer(text))
    if not matches:
        return None
    # Check for compound '1 hour 15 minutes' or pick longest duration mentioned
    total_combo = 0
    has_hour = False
    has_min = False
    best_single = 0
    for m in matches:
        val = float(m.group(2))
        unit = m.group(3).lower()
        if unit.startswith(("hour", "hr")):
            secs = int(round(val * 3600))
            has_hour = True
            total_combo += secs
        elif unit.startswith("min"):
            secs = int(round(val * 60))
            has_min = True
            total_combo += secs
        else:
            secs = int(round(val))
        if secs > best_single:
            best_single = secs
    if has_hour and has_min and total_combo <= 12 * 3600:
        return total_combo
    return best_single if best_single >= 10 else None


def _normalize_item_key(name: str, unit: str) -> Tuple[str, str]:
    clean_name = re.sub(r"\s+", " ", (name or "").strip().lower())
    clean_unit = re.sub(r"\s+", " ", (unit or "").strip().lower()).rstrip(".")
    unit_aliases = {
        "tbsps": "tbsp",
        "tablespoons": "tbsp",
        "tablespoon": "tbsp",
        "tsps": "tsp",
        "teaspoons": "tsp",
        "teaspoon": "tsp",
        "cups": "cup",
        "ounces": "oz",
        "ounce": "oz",
        "pounds": "lb",
        "pound": "lb",
        "lbs": "lb",
        "cloves": "clove",
        "grams": "g",
        "gram": "g",
        "kilograms": "kg",
        "kilogram": "kg",
        "liters": "l",
        "liter": "l",
        "milliliters": "ml",
        "milliliter": "ml",
    }
    clean_unit = unit_aliases.get(clean_unit, clean_unit)
    return clean_name, clean_unit


def _starter_recipes() -> List[Dict[str, Any]]:
    return [
        {
            "title": "Cast-Iron Pan-Seared Chicken Thighs with Shallot Dijon Sauce",
            "subtitle": "Crispy-skin weeknight skillet dinner with white wine pan jus",
            "description": "Bone-in, skin-on thighs rendered crisp in cast iron and finished with shallots, garlic, thyme, dry white wine, and whole-grain Dijon.",
            "cuisine": "French-American",
            "category": "Dinner",
            "servings": 4,
            "prep_minutes": 10,
            "cook_minutes": 25,
            "calories": 540,
            "protein_g": 38,
            "carbs_g": 6,
            "fat_g": 36,
            "tags": ["weeknight", "cast-iron", "high-protein", "one-pan"],
            "equipment": ["Cast Iron Skillet", "Instant-Read Thermometer"],
            "source_type": "seed",
            "notes": "Start thighs skin-side down in a cold or barely warm cast-iron pan for maximum fat rendering.",
            "ingredients": [
                {"amount": 2.0, "unit": "lb", "item": "bone-in skin-on chicken thighs", "prep": "patted very dry", "aisle": "Meat & Seafood"},
                {"amount": 1.5, "unit": "tsp", "item": "kosher salt", "prep": "", "aisle": "Spices & Oils"},
                {"amount": 0.5, "unit": "tsp", "item": "black pepper", "prep": "freshly cracked", "aisle": "Spices & Oils"},
                {"amount": 1.0, "unit": "tbsp", "item": "olive oil", "prep": "", "aisle": "Spices & Oils"},
                {"amount": 3.0, "unit": "", "item": "shallots", "prep": "thinly sliced", "aisle": "Produce"},
                {"amount": 3.0, "unit": "clove", "item": "garlic", "prep": "smashed", "aisle": "Produce"},
                {"amount": 0.5, "unit": "cup", "item": "dry white wine", "prep": "Sauvignon Blanc or Pinot Grigio", "aisle": "Pantry & Dry Goods"},
                {"amount": 0.75, "unit": "cup", "item": "chicken stock", "prep": "low-sodium", "aisle": "Pantry & Dry Goods"},
                {"amount": 1.5, "unit": "tbsp", "item": "Dijon mustard", "prep": "", "aisle": "Spices & Oils"},
                {"amount": 2.0, "unit": "tbsp", "item": "unsalted butter", "prep": "cold, cubed", "aisle": "Dairy & Eggs"},
                {"amount": 4.0, "unit": "sprig", "item": "fresh thyme", "prep": "", "aisle": "Produce"},
            ],
            "steps": [
                {"step_num": 1, "instruction": "Pat chicken thighs completely dry with paper towels and season all over with kosher salt and black pepper.", "duration_sec": None, "tip": "Dry skin is the secret to shatteringly crisp sear."},
                {"step_num": 2, "instruction": "Place thighs skin-side down in a 12-inch cast-iron skillet with olive oil over medium heat. Sear undisturbed for 11 minutes until golden brown and crisp.", "duration_sec": 660, "tip": "Press gently with a spatula if skin curls."},
                {"step_num": 3, "instruction": "Flip chicken and cook for 8 minutes until an instant-read thermometer in the thickest part reads 170°F. Transfer chicken to a warm plate.", "duration_sec": 480, "tip": "Thighs stay juicier when pulled around 170-175°F."},
                {"step_num": 4, "instruction": "Pour off excess fat leaving 1 tbsp. Sauté sliced shallots, garlic, and thyme over medium-low heat for 3 minutes until softened.", "duration_sec": 180, "tip": ""},
                {"step_num": 5, "instruction": "Deglaze with dry white wine, scraping up browned fond, and simmer for 3 minutes until reduced by half. Stir in chicken stock and Dijon mustard, then boil 3 minutes to thicken slightly.", "duration_sec": 360, "tip": ""},
                {"step_num": 6, "instruction": "Remove from heat and swirl in cold cubed butter until glossy. Spoon sauce around (not over) the crispy chicken skin and serve.", "duration_sec": None, "tip": ""},
            ],
        },
        {
            "title": "Dutch Oven Red Wine Short Rib Ragù with Pappardelle",
            "subtitle": "Deeply caramelized beef short ribs braised in Cabernet & San Marzano tomatoes",
            "description": "Weekend showstopper braised low and slow in an enameled Dutch oven until fork-tender, tossed with wide pappardelle and aged Parmigiano.",
            "cuisine": "Italian",
            "category": "Dinner",
            "servings": 4,
            "prep_minutes": 25,
            "cook_minutes": 150,
            "calories": 760,
            "protein_g": 44,
            "carbs_g": 52,
            "fat_g": 38,
            "tags": ["weekend", "dutch-oven", "comfort", "braise"],
            "equipment": ["Enameled Dutch Oven", "Convection Oven", "Chef's Knives"],
            "source_type": "seed",
            "notes": "Even better the next day — skim chilled fat from the surface before reheating.",
            "ingredients": [
                {"amount": 3.0, "unit": "lb", "item": "bone-in beef short ribs", "prep": "trimmed", "aisle": "Meat & Seafood"},
                {"amount": 1.0, "unit": "tbsp", "item": "olive oil", "prep": "", "aisle": "Spices & Oils"},
                {"amount": 1.0, "unit": "", "item": "yellow onion", "prep": "finely diced", "aisle": "Produce"},
                {"amount": 2.0, "unit": "", "item": "carrots", "prep": "finely diced", "aisle": "Produce"},
                {"amount": 2.0, "unit": "stalk", "item": "celery", "prep": "finely diced", "aisle": "Produce"},
                {"amount": 4.0, "unit": "clove", "item": "garlic", "prep": "minced", "aisle": "Produce"},
                {"amount": 2.0, "unit": "tbsp", "item": "tomato paste", "prep": "", "aisle": "Pantry & Dry Goods"},
                {"amount": 1.0, "unit": "cup", "item": "dry red wine", "prep": "Cabernet or Chianti", "aisle": "Pantry & Dry Goods"},
                {"amount": 14.0, "unit": "oz", "item": "crushed San Marzano tomatoes", "prep": "1 can", "aisle": "Pantry & Dry Goods"},
                {"amount": 1.5, "unit": "cup", "item": "beef broth", "prep": "", "aisle": "Pantry & Dry Goods"},
                {"amount": 12.0, "unit": "oz", "item": "pappardelle pasta", "prep": "", "aisle": "Pantry & Dry Goods"},
                {"amount": 0.5, "unit": "cup", "item": "Parmigiano-Reggiano", "prep": "freshly grated", "aisle": "Dairy & Eggs"},
            ],
            "steps": [
                {"step_num": 1, "instruction": "Preheat convection oven to 325°F. Season short ribs liberally with salt and pepper and sear in olive oil in an enameled Dutch oven in batches for 8 minutes until deeply browned on all sides.", "duration_sec": 480, "tip": "Don't crowd the pot or the beef will steam instead of crusting."},
                {"step_num": 2, "instruction": "Sauté onion, carrot, and celery in the rendered fat for 7 minutes until lightly caramelized. Add garlic and tomato paste and stir 2 minutes.", "duration_sec": 540, "tip": ""},
                {"step_num": 3, "instruction": "Pour in red wine and simmer for 5 minutes to burn off alcohol. Stir in crushed tomatoes, beef broth, and nestle ribs back in.", "duration_sec": 300, "tip": ""},
                {"step_num": 4, "instruction": "Cover with lid and transfer to oven for 2 hours 15 minutes until beef shreds effortlessly with a fork.", "duration_sec": 8100, "tip": "Check liquid level halfway through."},
                {"step_num": 5, "instruction": "Shred meat discarding bones and excess fat, fold back into sauce. Boil pappardelle in salted water for 8 minutes until al dente, then toss with ragù, pasta water, and Parmigiano.", "duration_sec": 480, "tip": ""},
            ],
        },
        {
            "title": "Sheet-Pan Miso-Glazed Salmon & Charred Broccolini",
            "subtitle": "Caramelized white miso, mirin, and ginger salmon in 25 minutes",
            "description": "High-heat convection sheet-pan dinner pairing sweet-savory white miso salmon fillets with blistered sesame broccolini.",
            "cuisine": "Japanese-Inspired",
            "category": "Dinner",
            "servings": 4,
            "prep_minutes": 10,
            "cook_minutes": 15,
            "calories": 520,
            "protein_g": 41,
            "carbs_g": 24,
            "fat_g": 27,
            "tags": ["weeknight", "sheet-pan", "healthy", "30-minute"],
            "equipment": ["Convection Oven", "Half-Sheet Pans", "Instant-Read Thermometer"],
            "source_type": "seed",
            "notes": "Watch closely under the broiler in the final 2 minutes — miso sugars caramelize fast.",
            "ingredients": [
                {"amount": 4.0, "unit": "", "item": "salmon fillets", "prep": "6 oz each, patted dry", "aisle": "Meat & Seafood"},
                {"amount": 3.0, "unit": "tbsp", "item": "white miso paste", "prep": "", "aisle": "Spices & Oils"},
                {"amount": 2.0, "unit": "tbsp", "item": "mirin", "prep": "", "aisle": "Spices & Oils"},
                {"amount": 1.0, "unit": "tbsp", "item": "soy sauce", "prep": "", "aisle": "Spices & Oils"},
                {"amount": 1.0, "unit": "tbsp", "item": "honey", "prep": "", "aisle": "Spices & Oils"},
                {"amount": 1.0, "unit": "tbsp", "item": "fresh ginger", "prep": "finely grated", "aisle": "Produce"},
                {"amount": 1.5, "unit": "lb", "item": "broccolini", "prep": "trimmed", "aisle": "Produce"},
                {"amount": 1.5, "unit": "tbsp", "item": "olive oil", "prep": "", "aisle": "Spices & Oils"},
                {"amount": 1.0, "unit": "tsp", "item": "sesame oil", "prep": "toasted", "aisle": "Spices & Oils"},
                {"amount": 2.0, "unit": "", "item": "scallions", "prep": "thinly sliced", "aisle": "Produce"},
            ],
            "steps": [
                {"step_num": 1, "instruction": "Preheat convection oven to 425°F and line a half-sheet pan with foil or parchment. Whisk together white miso, mirin, soy sauce, honey, and grated ginger.", "duration_sec": None, "tip": ""},
                {"step_num": 2, "instruction": "Toss broccolini with olive oil, salt, and pepper on the sheet pan and roast for 5 minutes to get a head start.", "duration_sec": 300, "tip": ""},
                {"step_num": 3, "instruction": "Nestle salmon fillets onto the pan, brush generously with miso glaze, and roast for 10 minutes until salmon hits 125-130°F internally.", "duration_sec": 600, "tip": ""},
                {"step_num": 4, "instruction": "Switch oven to Broil High for 2 minutes to blister the glaze and char broccolini tips. Drizzle broccolini with toasted sesame oil and scatter scallions.", "duration_sec": 120, "tip": "Keep the oven door slightly ajar and watch continuously."},
            ],
        },
        {
            "title": "25-Minute Spicy Garlic Shrimp & Calabrian Chili Bucatini",
            "subtitle": "Fast pantry-friendly pasta with lemon, white wine, and crispy garlic",
            "description": "Sweet wild shrimp sautéed briefly in garlic oil, Calabrian chili paste, white wine, and bright lemon zest tossed with glossy bucatini.",
            "cuisine": "Italian",
            "category": "Dinner",
            "servings": 4,
            "prep_minutes": 10,
            "cook_minutes": 15,
            "calories": 580,
            "protein_g": 34,
            "carbs_g": 64,
            "fat_g": 18,
            "tags": ["weeknight", "30-minute", "pasta", "seafood"],
            "equipment": ["Stainless Sauté Pan"],
            "source_type": "seed",
            "notes": "Pull shrimp off heat the moment they curl into C-shapes so they stay snappy.",
            "ingredients": [
                {"amount": 12.0, "unit": "oz", "item": "bucatini pasta", "prep": "", "aisle": "Pantry & Dry Goods"},
                {"amount": 1.25, "unit": "lb", "item": "large shrimp", "prep": "peeled & deveined", "aisle": "Meat & Seafood"},
                {"amount": 3.0, "unit": "tbsp", "item": "olive oil", "prep": "", "aisle": "Spices & Oils"},
                {"amount": 6.0, "unit": "clove", "item": "garlic", "prep": "thinly sliced", "aisle": "Produce"},
                {"amount": 1.5, "unit": "tbsp", "item": "Calabrian chili paste", "prep": "or 1 tsp red pepper flakes", "aisle": "Spices & Oils"},
                {"amount": 0.5, "unit": "cup", "item": "dry white wine", "prep": "", "aisle": "Pantry & Dry Goods"},
                {"amount": 2.0, "unit": "tbsp", "item": "unsalted butter", "prep": "", "aisle": "Dairy & Eggs"},
                {"amount": 1.0, "unit": "", "item": "lemon", "prep": "zested & juiced", "aisle": "Produce"},
                {"amount": 0.33, "unit": "cup", "item": "fresh parsley", "prep": "finely chopped", "aisle": "Produce"},
            ],
            "steps": [
                {"step_num": 1, "instruction": "Boil bucatini in generously salted water for 9 minutes until just shy of al dente; reserve 1 cup pasta water before draining.", "duration_sec": 540, "tip": ""},
                {"step_num": 2, "instruction": "While pasta cooks, sear seasoned shrimp in olive oil in a wide stainless sauté pan for 2 minutes until pink on one side, then transfer to a bowl.", "duration_sec": 120, "tip": ""},
                {"step_num": 3, "instruction": "Gently sauté sliced garlic and Calabrian chili paste over medium-low heat for 2 minutes until fragrant without browning.", "duration_sec": 120, "tip": ""},
                {"step_num": 4, "instruction": "Add white wine and simmer 2 minutes, then toss in bucatini, butter, 1/3 cup pasta water, lemon zest, lemon juice, shrimp, and parsley for 1 minute until silky.", "duration_sec": 120, "tip": ""},
            ],
        },
    ]


def get_chef_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    target = db_path or CHEF_DB_PATH
    resolved = str(Path(target).resolve())
    if resolved not in _CHEF_INITIALIZED_PATHS:
        init_chef_db(target)
    return get_connection(target)


def init_chef_db(db_path: Optional[Path] = None) -> None:
    target = db_path or CHEF_DB_PATH
    resolved = str(Path(target).resolve())
    with _CHEF_SCHEMA_LOCK:
        conn = get_connection(target)
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS chef_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chef_recipes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    subtitle TEXT NOT NULL DEFAULT '',
                    description TEXT NOT NULL DEFAULT '',
                    cuisine TEXT NOT NULL DEFAULT '',
                    category TEXT NOT NULL DEFAULT 'Dinner',
                    servings INTEGER NOT NULL DEFAULT 4,
                    prep_minutes INTEGER NOT NULL DEFAULT 15,
                    cook_minutes INTEGER NOT NULL DEFAULT 25,
                    ingredients_json TEXT NOT NULL DEFAULT '[]',
                    steps_json TEXT NOT NULL DEFAULT '[]',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    equipment_json TEXT NOT NULL DEFAULT '[]',
                    calories INTEGER,
                    protein_g INTEGER,
                    carbs_g INTEGER,
                    fat_g INTEGER,
                    source_type TEXT NOT NULL DEFAULT 'manual',
                    source_url TEXT NOT NULL DEFAULT '',
                    image_url TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    favorite INTEGER NOT NULL DEFAULT 0,
                    rating INTEGER,
                    cook_count INTEGER NOT NULL DEFAULT 0,
                    last_cooked_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_chef_recipes_cat ON chef_recipes(category, favorite DESC, updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_chef_recipes_order ON chef_recipes(favorite DESC, updated_at DESC, id DESC);

                CREATE TABLE IF NOT EXISTS chef_cook_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    recipe_id INTEGER NOT NULL,
                    cooked_at TEXT NOT NULL,
                    rating INTEGER,
                    notes TEXT NOT NULL DEFAULT '',
                    tweaks TEXT NOT NULL DEFAULT '',
                    photo_url TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY (recipe_id) REFERENCES chef_recipes(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_chef_logs_recipe ON chef_cook_logs(recipe_id, cooked_at DESC);

                CREATE TABLE IF NOT EXISTS chef_meal_plan (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_date TEXT NOT NULL,
                    meal_slot TEXT NOT NULL DEFAULT 'dinner',
                    recipe_id INTEGER,
                    custom_title TEXT NOT NULL DEFAULT '',
                    servings INTEGER NOT NULL DEFAULT 4,
                    prep_reminder_time TEXT NOT NULL DEFAULT '',
                    prep_reminder_text TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (recipe_id) REFERENCES chef_recipes(id) ON DELETE SET NULL
                );

                CREATE INDEX IF NOT EXISTS idx_chef_plan_date ON chef_meal_plan(plan_date, meal_slot);

                CREATE TABLE IF NOT EXISTS chef_grocery_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    item_name TEXT NOT NULL,
                    amount REAL,
                    unit TEXT NOT NULL DEFAULT '',
                    aisle TEXT NOT NULL DEFAULT 'Other',
                    checked INTEGER NOT NULL DEFAULT 0,
                    source_recipe_ids_json TEXT NOT NULL DEFAULT '[]',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chef_collections (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    description TEXT NOT NULL DEFAULT '',
                    color TEXT NOT NULL DEFAULT 'orange',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chef_collection_items (
                    collection_id INTEGER NOT NULL,
                    recipe_id INTEGER NOT NULL,
                    added_at TEXT NOT NULL,
                    PRIMARY KEY (collection_id, recipe_id),
                    FOREIGN KEY (collection_id) REFERENCES chef_collections(id) ON DELETE CASCADE,
                    FOREIGN KEY (recipe_id) REFERENCES chef_recipes(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_chef_coll_items_recipe ON chef_collection_items(recipe_id);

                CREATE VIRTUAL TABLE IF NOT EXISTS chef_recipes_fts USING fts5(
                    recipe_id UNINDEXED,
                    title,
                    subtitle,
                    cuisine,
                    category,
                    source_domain,
                    tags_text,
                    ingredients_text,
                    tokenize='porter unicode61'
                );

                CREATE TABLE IF NOT EXISTS chef_recipe_ingredients (
                    recipe_id INTEGER NOT NULL,
                    token TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_chef_ri_token ON chef_recipe_ingredients(token, recipe_id);
                CREATE INDEX IF NOT EXISTS idx_chef_ri_recipe ON chef_recipe_ingredients(recipe_id);
                """
            )

            cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(chef_recipes)").fetchall()}
            if "source_domain" not in cols:
                conn.execute("ALTER TABLE chef_recipes ADD COLUMN source_domain TEXT NOT NULL DEFAULT ''")

            conn.executescript(
                """
                CREATE INDEX IF NOT EXISTS idx_chef_recipes_cal ON chef_recipes(calories, protein_g);
                CREATE INDEX IF NOT EXISTS idx_chef_recipes_source ON chef_recipes(source_domain);
                CREATE INDEX IF NOT EXISTS idx_chef_recipes_cuisine ON chef_recipes(cuisine);
                CREATE INDEX IF NOT EXISTS idx_chef_recipes_type ON chef_recipes(source_type);
                """
            )

            conn.execute(
                "INSERT OR IGNORE INTO chef_settings (key, value) VALUES ('default_servings', '4')"
            )
            conn.execute(
                "INSERT OR IGNORE INTO chef_settings (key, value) VALUES ('dietary_notes', '')"
            )
            conn.execute(
                "INSERT OR IGNORE INTO chef_settings (key, value) VALUES ('equipment', ?)",
                (json.dumps(DEFAULT_EQUIPMENT),),
            )
            conn.execute(
                "INSERT OR IGNORE INTO chef_settings (key, value) VALUES ('pantry_staples', ?)",
                (json.dumps(DEFAULT_PANTRY_STAPLES),),
            )
            conn.execute(
                "INSERT OR IGNORE INTO chef_settings (key, value) VALUES ('quick_add_ingredients', ?)",
                (json.dumps(DEFAULT_QUICK_ADD_INGREDIENTS),),
            )

            coll_seeded = conn.execute(
                "SELECT value FROM chef_settings WHERE key = 'chef_collections_seeded'"
            ).fetchone()
            if coll_seeded is None:
                now_coll = datetime.now(timezone.utc).isoformat()
                for c_name, c_desc, c_color in (
                    ("Weeknight Rotation", "Go-to fast weeknight dinners", "orange"),
                    ("Dinner Party", "Impressive crowd-pleasers & slow braises", "amber"),
                    ("High-Protein Favorites", "Lean protein-forward meals", "emerald"),
                ):
                    conn.execute(
                        "INSERT OR IGNORE INTO chef_collections (name, description, color, created_at) VALUES (?, ?, ?, ?)",
                        (c_name, c_desc, c_color, now_coll),
                    )
                conn.execute(
                    "INSERT OR IGNORE INTO chef_settings (key, value) VALUES ('chef_collections_seeded', 'true')"
                )

            seeded_row = conn.execute(
                "SELECT value FROM chef_settings WHERE key = 'chef_seeded'"
            ).fetchone()
            if seeded_row is None:
                existing_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM chef_recipes").fetchone()["cnt"]
                if existing_cnt == 0:
                    now_iso = datetime.now(timezone.utc).isoformat()
                    for rec in _starter_recipes():
                        conn.execute(
                            """
                            INSERT INTO chef_recipes (
                                title, subtitle, description, cuisine, category, servings,
                                prep_minutes, cook_minutes, ingredients_json, steps_json,
                                tags_json, equipment_json, calories, protein_g, carbs_g, fat_g,
                                source_type, source_url, image_url, notes, favorite, rating,
                                cook_count, last_cooked_at, created_at, updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', '', ?, 0, NULL, 0, NULL, ?, ?)
                            """,
                            (
                                rec["title"],
                                rec["subtitle"],
                                rec["description"],
                                rec["cuisine"],
                                rec["category"],
                                rec["servings"],
                                rec["prep_minutes"],
                                rec["cook_minutes"],
                                json.dumps(rec["ingredients"]),
                                json.dumps(rec["steps"]),
                                json.dumps(rec["tags"]),
                                json.dumps(rec["equipment"]),
                                rec["calories"],
                                rec["protein_g"],
                                rec["carbs_g"],
                                rec["fat_g"],
                                rec["source_type"],
                                rec["notes"],
                                now_iso,
                                now_iso,
                            ),
                        )
                conn.execute(
                    "INSERT OR IGNORE INTO chef_settings (key, value) VALUES ('chef_seeded', 'true')"
                )

            conn.commit()
            _CHEF_INITIALIZED_PATHS.add(resolved)
        finally:
            conn.close()


def _loads_json_list(raw: Optional[str]) -> List[Any]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, list) else []
    except Exception:
        return []


def _row_to_recipe(row: sqlite3.Row, logs: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    raw_ings = _loads_json_list(row["ingredients_json"])
    ingredients: List[Dict[str, Any]] = []
    for ing in raw_ings:
        if isinstance(ing, dict) and ing.get("item"):
            item_name = str(ing["item"]).strip()
            ingredients.append(
                {
                    "amount": float(ing["amount"]) if ing.get("amount") is not None else None,
                    "unit": str(ing.get("unit") or "").strip(),
                    "item": item_name,
                    "prep": str(ing.get("prep") or "").strip(),
                    "aisle": classify_aisle(item_name, str(ing.get("aisle") or "Other")),
                    "optional": bool(ing.get("optional", False)),
                }
            )
        elif isinstance(ing, str) and ing.strip():
            ingredients.append(
                {
                    "amount": None,
                    "unit": "",
                    "item": ing.strip(),
                    "prep": "",
                    "aisle": classify_aisle(ing.strip()),
                    "optional": False,
                }
            )

    raw_steps = _loads_json_list(row["steps_json"])
    steps: List[Dict[str, Any]] = []
    for idx, st in enumerate(raw_steps, 1):
        if isinstance(st, dict) and st.get("instruction"):
            inst = str(st["instruction"]).strip()
            dur = st.get("duration_sec")
            if dur is None:
                dur = parse_step_duration_seconds(inst)
            else:
                dur = int(dur)
            steps.append(
                {
                    "step_num": int(st.get("step_num") or idx),
                    "instruction": inst,
                    "duration_sec": dur,
                    "tip": str(st.get("tip") or "").strip(),
                }
            )
        elif isinstance(st, str) and st.strip():
            inst = st.strip()
            steps.append(
                {
                    "step_num": idx,
                    "instruction": inst,
                    "duration_sec": parse_step_duration_seconds(inst),
                    "tip": "",
                }
            )

    prep_min = int(row["prep_minutes"] or 0)
    cook_min = int(row["cook_minutes"] or 0)
    return {
        "id": int(row["id"]),
        "title": str(row["title"]),
        "subtitle": str(row["subtitle"] or ""),
        "description": str(row["description"] or ""),
        "cuisine": str(row["cuisine"] or ""),
        "category": str(row["category"] or "Dinner"),
        "servings": int(row["servings"] or 4),
        "prep_minutes": prep_min,
        "cook_minutes": cook_min,
        "total_minutes": prep_min + cook_min,
        "ingredients": ingredients,
        "steps": steps,
        "tags": [str(x) for x in _loads_json_list(row["tags_json"]) if str(x).strip()],
        "equipment": [str(x) for x in _loads_json_list(row["equipment_json"]) if str(x).strip()],
        "calories": int(row["calories"]) if row["calories"] is not None else None,
        "protein_g": int(row["protein_g"]) if row["protein_g"] is not None else None,
        "carbs_g": int(row["carbs_g"]) if row["carbs_g"] is not None else None,
        "fat_g": int(row["fat_g"]) if row["fat_g"] is not None else None,
        "source_type": str(row["source_type"] or "manual"),
        "source_url": str(row["source_url"] or ""),
        "source_domain": str(row["source_domain"] or "") if "source_domain" in row.keys() else "",
        "image_url": str(row["image_url"] or ""),
        "notes": str(row["notes"] or ""),
        "favorite": bool(row["favorite"]),
        "rating": int(row["rating"]) if row["rating"] is not None else None,
        "cook_count": int(row["cook_count"] or 0),
        "last_cooked_at": row["last_cooked_at"],
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
        "logs": logs if logs is not None else [],
    }


def _row_to_cook_log(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(row["id"]),
        "recipe_id": int(row["recipe_id"]),
        "cooked_at": str(row["cooked_at"]),
        "rating": int(row["rating"]) if row["rating"] is not None else None,
        "notes": str(row["notes"] or ""),
        "tweaks": str(row["tweaks"] or ""),
        "photo_url": str(row["photo_url"] or ""),
    }


def _row_to_grocery(row: sqlite3.Row) -> Dict[str, Any]:
    raw_src = _loads_json_list(row["source_recipe_ids_json"])
    src_ids: List[int] = []
    for x in raw_src:
        try:
            src_ids.append(int(x))
        except (TypeError, ValueError):
            continue
    return {
        "id": int(row["id"]),
        "item_name": str(row["item_name"]),
        "amount": float(row["amount"]) if row["amount"] is not None else None,
        "unit": str(row["unit"] or ""),
        "aisle": classify_aisle(str(row["item_name"]), str(row["aisle"] or "Other")),
        "checked": bool(row["checked"]),
        "source_recipe_ids": src_ids,
        "notes": str(row["notes"] or ""),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def get_kaggle_credentials(conn: Optional[sqlite3.Connection] = None) -> Tuple[str, str]:
    """Resolve Kaggle (username, key) from chef_settings, environment variables, or ~/.kaggle/kaggle.json."""
    u = ""
    k = ""
    if conn is not None:
        try:
            rows = conn.execute(
                "SELECT key, value FROM chef_settings WHERE key IN ('kaggle_username', 'kaggle_key')"
            ).fetchall()
            kv = {str(r["key"]): str(r["value"]).strip() for r in rows}
            u = kv.get("kaggle_username", "")
            k = kv.get("kaggle_key", "")
        except Exception:
            pass
    if u and k:
        return u, k

    env_u = (os.environ.get("KAGGLE_USERNAME") or "").strip()
    env_k = (os.environ.get("KAGGLE_KEY") or "").strip()
    if env_u and env_k:
        return env_u, env_k

    kfile = Path.home() / ".kaggle" / "kaggle.json"
    if kfile.is_file():
        try:
            data = json.loads(kfile.read_text(encoding="utf-8"))
            fu = str(data.get("username") or "").strip()
            fk = str(data.get("key") or "").strip()
            if fu and fk:
                return fu, fk
        except Exception:
            pass
    return u, ""


def get_chef_settings(conn: sqlite3.Connection) -> Dict[str, Any]:
    rows = conn.execute("SELECT key, value FROM chef_settings").fetchall()
    kv = {str(r["key"]): str(r["value"]) for r in rows}
    try:
        servings = max(1, min(24, int(kv.get("default_servings", "4"))))
    except ValueError:
        servings = 4
    dietary_notes = kv.get("dietary_notes", "")
    eq = list(DEFAULT_EQUIPMENT)
    if kv.get("equipment"):
        try:
            parsed = json.loads(kv["equipment"])
            if isinstance(parsed, list):
                eq = [str(x).strip() for x in parsed if str(x).strip()]
        except Exception:
            pass
    pantry = list(DEFAULT_PANTRY_STAPLES)
    if kv.get("pantry_staples"):
        try:
            parsed_p = json.loads(kv["pantry_staples"])
            if isinstance(parsed_p, list):
                pantry = [str(x).strip().lower() for x in parsed_p if str(x).strip()]
        except Exception:
            pass
    quick_add = list(DEFAULT_QUICK_ADD_INGREDIENTS)
    if kv.get("quick_add_ingredients"):
        try:
            parsed_q = json.loads(kv["quick_add_ingredients"])
            if isinstance(parsed_q, list):
                quick_add = [str(x).strip().lower() for x in parsed_q if str(x).strip()]
        except Exception:
            pass
    k_user, k_key = get_kaggle_credentials(conn)
    return {
        "default_servings": servings,
        "dietary_notes": dietary_notes,
        "equipment": eq,
        "pantry_staples": pantry,
        "quick_add_ingredients": quick_add,
        "kaggle_username": k_user,
        "kaggle_key_configured": bool(k_user and k_key),
    }


def update_chef_settings(
    conn: sqlite3.Connection,
    *,
    default_servings: Optional[int] = None,
    dietary_notes: Optional[str] = None,
    equipment: Optional[List[str]] = None,
    pantry_staples: Optional[List[str]] = None,
    quick_add_ingredients: Optional[List[str]] = None,
    kaggle_username: Optional[str] = None,
    kaggle_key: Optional[str] = None,
) -> Dict[str, Any]:
    if default_servings is not None:
        val = str(max(1, min(24, int(default_servings))))
        conn.execute(
            "INSERT OR REPLACE INTO chef_settings (key, value) VALUES ('default_servings', ?)",
            (val,),
        )
    if dietary_notes is not None:
        conn.execute(
            "INSERT OR REPLACE INTO chef_settings (key, value) VALUES ('dietary_notes', ?)",
            (str(dietary_notes).strip(),),
        )
    if equipment is not None:
        clean_eq = [str(x).strip() for x in equipment if str(x).strip()]
        conn.execute(
            "INSERT OR REPLACE INTO chef_settings (key, value) VALUES ('equipment', ?)",
            (json.dumps(clean_eq),),
        )
    if pantry_staples is not None:
        clean_pantry: List[str] = []
        seen_p: set[str] = set()
        for x in pantry_staples:
            sx = str(x).strip().lower()
            if sx and sx not in seen_p:
                seen_p.add(sx)
                clean_pantry.append(sx)
        conn.execute(
            "INSERT OR REPLACE INTO chef_settings (key, value) VALUES ('pantry_staples', ?)",
            (json.dumps(clean_pantry),),
        )
    if quick_add_ingredients is not None:
        clean_quick: List[str] = []
        seen_q: set[str] = set()
        for x in quick_add_ingredients:
            sx = str(x).strip().lower()
            if sx and sx not in seen_q:
                seen_q.add(sx)
                clean_quick.append(sx)
        conn.execute(
            "INSERT OR REPLACE INTO chef_settings (key, value) VALUES ('quick_add_ingredients', ?)",
            (json.dumps(clean_quick),),
        )
    if kaggle_username is not None:
        conn.execute(
            "INSERT OR REPLACE INTO chef_settings (key, value) VALUES ('kaggle_username', ?)",
            (str(kaggle_username).strip(),),
        )
    if kaggle_key is not None:
        clean_key = str(kaggle_key).strip()
        if clean_key == "":
            conn.execute("DELETE FROM chef_settings WHERE key = 'kaggle_key'")
        else:
            conn.execute(
                "INSERT OR REPLACE INTO chef_settings (key, value) VALUES ('kaggle_key', ?)",
                (clean_key,),
            )
    conn.commit()
    return get_chef_settings(conn)


def _sql_like_pattern(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def list_recipes(
    conn: sqlite3.Connection,
    *,
    q: str = "",
    category: str = "",
    favorite_only: bool = False,
    max_minutes: Optional[int] = None,
    max_calories: Optional[int] = None,
    tag: str = "",
    limit: int = 500,
) -> List[Dict[str, Any]]:
    ql = (q or "").strip().lower()
    catl = (category or "").strip().lower()
    tagl = (tag or "").strip().lower()
    safe_limit = max(1, int(limit))

    where_clauses: List[str] = []
    params: List[Any] = []
    if favorite_only:
        where_clauses.append("favorite = 1")
    if catl and catl != "all":
        where_clauses.append("LOWER(category) = ?")
        params.append(catl)
    if max_minutes is not None:
        where_clauses.append("(prep_minutes + cook_minutes) <= ?")
        params.append(int(max_minutes))
    if max_calories is not None:
        where_clauses.append("(calories IS NULL OR calories <= ?)")
        params.append(int(max_calories))
    if tagl:
        where_clauses.append("LOWER(tags_json) LIKE ? ESCAPE '\\'")
        params.append(_sql_like_pattern(tagl))
    if ql:
        pat = _sql_like_pattern(ql)
        where_clauses.append(
            "(LOWER(title) LIKE ? ESCAPE '\\' OR LOWER(subtitle) LIKE ? ESCAPE '\\' "
            "OR LOWER(cuisine) LIKE ? ESCAPE '\\' OR LOWER(tags_json) LIKE ? ESCAPE '\\' "
            "OR LOWER(ingredients_json) LIKE ? ESCAPE '\\')"
        )
        params.extend([pat, pat, pat, pat, pat])

    sql = "SELECT * FROM chef_recipes"
    if where_clauses:
        sql += " WHERE " + " AND ".join(where_clauses)
    sql += " ORDER BY favorite DESC, updated_at DESC, id DESC"

    if not ql and not tagl:
        sql += " LIMIT ?"
        params.append(safe_limit)
        rows = conn.execute(sql, params).fetchall()
        return [_row_to_recipe(row) for row in rows]

    cur = conn.execute(sql, params)
    results: List[Dict[str, Any]] = []
    try:
        while len(results) < safe_limit:
            batch = cur.fetchmany(256)
            if not batch:
                break
            for row in batch:
                rec = _row_to_recipe(row)
                if tagl and not any(tagl in t.lower() for t in rec["tags"]):
                    continue
                if ql:
                    haystack = " ".join(
                        [
                            rec["title"],
                            rec["subtitle"],
                            rec["cuisine"],
                            " ".join(rec["tags"]),
                            " ".join(ing["item"] for ing in rec["ingredients"]),
                        ]
                    ).lower()
                    if ql not in haystack:
                        continue
                results.append(rec)
                if len(results) >= safe_limit:
                    break
    finally:
        cur.close()
    return results


def get_recipe(conn: sqlite3.Connection, recipe_id: int) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM chef_recipes WHERE id = ?", (recipe_id,)).fetchone()
    if row is None:
        return None
    log_rows = conn.execute(
        "SELECT * FROM chef_cook_logs WHERE recipe_id = ? ORDER BY cooked_at DESC, id DESC",
        (recipe_id,),
    ).fetchall()
    logs = [_row_to_cook_log(r) for r in log_rows]
    return _row_to_recipe(row, logs=logs)


def _normalize_recipe_ingredients_and_steps(
    payload: Dict[str, Any],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    ings_clean = []
    for ing in payload.get("ingredients") or []:
        if not isinstance(ing, dict):
            continue
        name = str(ing.get("item") or "").strip()
        if not name:
            continue
        ings_clean.append(
            {
                "amount": float(ing["amount"]) if ing.get("amount") is not None else None,
                "unit": str(ing.get("unit") or "").strip(),
                "item": name,
                "prep": str(ing.get("prep") or "").strip(),
                "aisle": classify_aisle(name, str(ing.get("aisle") or "Other")),
                "optional": bool(ing.get("optional", False)),
            }
        )

    steps_clean = []
    for idx, st in enumerate(payload.get("steps") or [], 1):
        if not isinstance(st, dict):
            continue
        inst = str(st.get("instruction") or "").strip()
        if not inst:
            continue
        dur = st.get("duration_sec")
        if dur is None:
            dur = parse_step_duration_seconds(inst)
        else:
            dur = int(dur)
        steps_clean.append(
            {
                "step_num": idx,
                "instruction": inst,
                "duration_sec": dur,
                "tip": str(st.get("tip") or "").strip(),
            }
        )
    return ings_clean, steps_clean


def create_recipe(conn: sqlite3.Connection, payload: Dict[str, Any]) -> Dict[str, Any]:
    from .nutrition_engine import (
        clean_image_url,
        estimate_nutrition_offline,
        extract_source_domain,
        normalize_cuisine,
    )
    from .search_engine import index_single_recipe

    now_iso = datetime.now(timezone.utc).isoformat()
    title = str(payload.get("title") or "").strip()
    if not title:
        raise ValueError("Recipe title is required.")

    ings_clean, steps_clean = _normalize_recipe_ingredients_and_steps(payload)
    servings_val = max(1, int(payload.get("servings") or 4))
    subtitle_val = str(payload.get("subtitle") or "").strip()
    src_url = str(payload.get("source_url") or "").strip()
    src_domain = str(payload.get("source_domain") or "").strip().lower() or extract_source_domain(src_url, subtitle_val)
    tags_clean = [str(t).strip() for t in (payload.get("tags") or []) if str(t).strip()]
    cuisine_val = normalize_cuisine(
        str(payload.get("cuisine") or "").strip(),
        title,
        tags_clean,
        ingredients=ings_clean,
        source_domain=src_domain,
    )
    image_val = clean_image_url(str(payload.get("image_url") or ""))

    cal_val = int(payload["calories"]) if payload.get("calories") is not None else None
    prot_val = int(payload["protein_g"]) if payload.get("protein_g") is not None else None
    carb_val = int(payload["carbs_g"]) if payload.get("carbs_g") is not None else None
    fat_val = int(payload["fat_g"]) if payload.get("fat_g") is not None else None
    if cal_val is None and ings_clean:
        est = estimate_nutrition_offline(ings_clean, servings_val)
        if est:
            cal_val = est["calories"]
            if prot_val is None:
                prot_val = est["protein_g"]
            if carb_val is None:
                carb_val = est["carbs_g"]
            if fat_val is None:
                fat_val = est["fat_g"]

    cur = conn.execute(
        """
        INSERT INTO chef_recipes (
            title, subtitle, description, cuisine, category, servings,
            prep_minutes, cook_minutes, ingredients_json, steps_json,
            tags_json, equipment_json, calories, protein_g, carbs_g, fat_g,
            source_type, source_url, source_domain, image_url, notes, favorite, rating,
            cook_count, last_cooked_at, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?, ?)
        """,
        (
            title,
            subtitle_val,
            str(payload.get("description") or "").strip(),
            cuisine_val,
            str(payload.get("category") or "Dinner").strip() or "Dinner",
            servings_val,
            max(0, int(payload.get("prep_minutes") if payload.get("prep_minutes") is not None else 15)),
            max(0, int(payload.get("cook_minutes") if payload.get("cook_minutes") is not None else 25)),
            json.dumps(ings_clean),
            json.dumps(steps_clean),
            json.dumps(tags_clean),
            json.dumps([str(e).strip() for e in (payload.get("equipment") or []) if str(e).strip()]),
            cal_val,
            prot_val,
            carb_val,
            fat_val,
            str(payload.get("source_type") or "manual").strip() or "manual",
            src_url,
            src_domain,
            image_val,
            str(payload.get("notes") or "").strip(),
            1 if payload.get("favorite") else 0,
            int(payload["rating"]) if payload.get("rating") is not None else None,
            now_iso,
            now_iso,
        ),
    )
    new_id = int(cur.lastrowid)
    conn.commit()
    try:
        index_single_recipe(conn, new_id)
    except Exception:
        pass
    return get_recipe(conn, new_id)  # type: ignore[return-value]


def bulk_create_recipes(
    conn: sqlite3.Connection,
    drafts: List[Dict[str, Any]],
    *,
    skip_duplicates: bool = True,
) -> Dict[str, Any]:
    """Insert multiple recipe drafts in chunked SQLite executemany batches with URL & title deduplication."""
    from .nutrition_engine import (
        clean_image_url,
        estimate_nutrition_offline,
        extract_source_domain,
        normalize_cuisine,
    )
    from .search_engine import index_recipe_ids

    existing_titles: set[str] = set()
    existing_urls: set[str] = set()
    if skip_duplicates:
        for row in conn.execute("SELECT LOWER(TRIM(title)) AS t, source_url FROM chef_recipes").fetchall():
            if row["t"]:
                existing_titles.add(str(row["t"]))
            if row["source_url"]:
                existing_urls.add(str(row["source_url"]).strip().lower())

    max_id_row = conn.execute("SELECT COALESCE(MAX(id), 0) AS m FROM chef_recipes").fetchone()
    max_id_before = int(max_id_row["m"]) if max_id_row else 0

    insert_sql = """
        INSERT INTO chef_recipes (
            title, subtitle, description, cuisine, category, servings,
            prep_minutes, cook_minutes, ingredients_json, steps_json,
            tags_json, equipment_json, calories, protein_g, carbs_g, fat_g,
            source_type, source_url, source_domain, image_url, notes, favorite, rating,
            cook_count, last_cooked_at, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?, ?)
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    imported_count = 0
    sample_titles: List[str] = []
    skipped = 0
    batch_rows: List[Tuple[Any, ...]] = []
    batch_size = 2000

    for payload in drafts:
        title = str(payload.get("title") or "").strip()
        if not title:
            continue
        title_key = title.lower()
        src_url = str(payload.get("source_url") or "").strip()
        url_key = src_url.lower()

        if skip_duplicates:
            if title_key in existing_titles or (url_key and url_key in existing_urls):
                skipped += 1
                continue
            existing_titles.add(title_key)
            if url_key:
                existing_urls.add(url_key)

        if payload.get("_pre_normalized"):
            ings_clean = payload.get("ingredients") or []
            steps_clean = payload.get("steps") or []
        else:
            ings_clean, steps_clean = _normalize_recipe_ingredients_and_steps(payload)

        servings_val = max(1, int(payload.get("servings") or 4))
        subtitle_val = str(payload.get("subtitle") or "").strip()
        src_domain = str(payload.get("source_domain") or "").strip().lower() or extract_source_domain(src_url, subtitle_val)

        cal_val = int(payload["calories"]) if payload.get("calories") is not None else None
        prot_val = int(payload["protein_g"]) if payload.get("protein_g") is not None else None
        carb_val = int(payload["carbs_g"]) if payload.get("carbs_g") is not None else None
        fat_val = int(payload["fat_g"]) if payload.get("fat_g") is not None else None
        if cal_val is None and ings_clean:
            est = estimate_nutrition_offline(ings_clean, servings_val)
            if est:
                cal_val = est["calories"]
                if prot_val is None:
                    prot_val = est["protein_g"]
                if carb_val is None:
                    carb_val = est["carbs_g"]
                if fat_val is None:
                    fat_val = est["fat_g"]

        tags_clean = [str(t).strip() for t in (payload.get("tags") or []) if str(t).strip()]
        cuisine_val = normalize_cuisine(
            str(payload.get("cuisine") or "").strip(),
            title,
            tags_clean,
            ingredients=ings_clean,
            source_domain=src_domain,
        )
        image_val = clean_image_url(str(payload.get("image_url") or ""))

        batch_rows.append(
            (
                title,
                subtitle_val,
                str(payload.get("description") or "").strip(),
                cuisine_val,
                str(payload.get("category") or "Dinner").strip() or "Dinner",
                servings_val,
                max(0, int(payload.get("prep_minutes") if payload.get("prep_minutes") is not None else 15)),
                max(0, int(payload.get("cook_minutes") if payload.get("cook_minutes") is not None else 25)),
                json.dumps(ings_clean),
                json.dumps(steps_clean),
                json.dumps(tags_clean),
                json.dumps([str(e).strip() for e in (payload.get("equipment") or []) if str(e).strip()]),
                cal_val,
                prot_val,
                carb_val,
                fat_val,
                str(payload.get("source_type") or "dataset").strip() or "dataset",
                src_url,
                src_domain,
                image_val,
                str(payload.get("notes") or "").strip(),
                1 if payload.get("favorite") else 0,
                int(payload["rating"]) if payload.get("rating") is not None else None,
                now_iso,
                now_iso,
            )
        )
        imported_count += 1
        if len(sample_titles) < 8:
            sample_titles.append(title)

        if len(batch_rows) >= batch_size:
            conn.executemany(insert_sql, batch_rows)
            conn.commit()
            batch_rows.clear()

    if batch_rows:
        conn.executemany(insert_sql, batch_rows)
        conn.commit()

    if imported_count > 0:
        try:
            new_ids = [
                int(r[0])
                for r in conn.execute(
                    "SELECT id FROM chef_recipes WHERE id > ? ORDER BY id", (max_id_before,)
                ).fetchall()
            ]
            index_recipe_ids(conn, new_ids)
        except Exception:
            pass

    return {
        "imported_count": imported_count,
        "skipped_duplicates": skipped,
        "imported_ids": [],
        "sample_titles": sample_titles,
    }


def update_recipe(conn: sqlite3.Connection, recipe_id: int, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    existing = get_recipe(conn, recipe_id)
    if existing is None:
        return None
    now_iso = datetime.now(timezone.utc).isoformat()
    merged = {**existing}
    for k, v in updates.items():
        if v is not None:
            merged[k] = v

    ings_clean = []
    for ing in merged.get("ingredients") or []:
        if not isinstance(ing, dict):
            continue
        name = str(ing.get("item") or "").strip()
        if not name:
            continue
        ings_clean.append(
            {
                "amount": float(ing["amount"]) if ing.get("amount") is not None else None,
                "unit": str(ing.get("unit") or "").strip(),
                "item": name,
                "prep": str(ing.get("prep") or "").strip(),
                "aisle": classify_aisle(name, str(ing.get("aisle") or "Other")),
                "optional": bool(ing.get("optional", False)),
            }
        )

    steps_clean = []
    for idx, st in enumerate(merged.get("steps") or [], 1):
        if not isinstance(st, dict):
            continue
        inst = str(st.get("instruction") or "").strip()
        if not inst:
            continue
        dur = st.get("duration_sec")
        if dur is None:
            dur = parse_step_duration_seconds(inst)
        else:
            dur = int(dur)
        steps_clean.append(
            {
                "step_num": idx,
                "instruction": inst,
                "duration_sec": dur,
                "tip": str(st.get("tip") or "").strip(),
            }
        )

    from .nutrition_engine import clean_image_url, extract_source_domain
    from .search_engine import index_single_recipe

    subtitle_val = str(merged.get("subtitle") or "").strip()
    src_url = str(merged.get("source_url") or "").strip()
    src_domain = str(merged.get("source_domain") or "").strip().lower() or extract_source_domain(src_url, subtitle_val)
    old_image_url = str(existing.get("image_url") or "").strip()
    new_image_url = clean_image_url(str(merged.get("image_url") or ""))

    conn.execute(
        """
        UPDATE chef_recipes SET
            title = ?, subtitle = ?, description = ?, cuisine = ?, category = ?,
            servings = ?, prep_minutes = ?, cook_minutes = ?,
            ingredients_json = ?, steps_json = ?, tags_json = ?, equipment_json = ?,
            calories = ?, protein_g = ?, carbs_g = ?, fat_g = ?,
            source_type = ?, source_url = ?, source_domain = ?, image_url = ?, notes = ?,
            favorite = ?, rating = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            str(merged.get("title") or "").strip() or existing["title"],
            subtitle_val,
            str(merged.get("description") or "").strip(),
            str(merged.get("cuisine") or "").strip(),
            str(merged.get("category") or "Dinner").strip() or "Dinner",
            max(1, int(merged.get("servings") or 4)),
            max(0, int(merged.get("prep_minutes") if merged.get("prep_minutes") is not None else 15)),
            max(0, int(merged.get("cook_minutes") if merged.get("cook_minutes") is not None else 25)),
            json.dumps(ings_clean),
            json.dumps(steps_clean),
            json.dumps([str(t).strip() for t in (merged.get("tags") or []) if str(t).strip()]),
            json.dumps([str(e).strip() for e in (merged.get("equipment") or []) if str(e).strip()]),
            int(merged["calories"]) if merged.get("calories") is not None else None,
            int(merged["protein_g"]) if merged.get("protein_g") is not None else None,
            int(merged["carbs_g"]) if merged.get("carbs_g") is not None else None,
            int(merged["fat_g"]) if merged.get("fat_g") is not None else None,
            str(merged.get("source_type") or "manual").strip(),
            src_url,
            src_domain,
            new_image_url,
            str(merged.get("notes") or "").strip(),
            1 if merged.get("favorite") else 0,
            int(merged["rating"]) if merged.get("rating") is not None else None,
            now_iso,
            recipe_id,
        ),
    )
    conn.commit()
    if old_image_url.startswith(_LOCAL_MEDIA_PREFIX) and old_image_url != new_image_url:
        _maybe_remove_local_media_file(conn, old_image_url)
    try:
        index_single_recipe(conn, recipe_id)
    except Exception:
        pass
    return get_recipe(conn, recipe_id)


def _maybe_remove_local_media_file(
    conn: sqlite3.Connection,
    image_url: str,
    *,
    media_dir: Optional[Path] = None,
) -> bool:
    """Delete a local Chef media file only when no recipe or cook log references it."""
    url = (image_url or "").strip()
    if not url.startswith(_LOCAL_MEDIA_PREFIX):
        return False
    fname = url[len(_LOCAL_MEDIA_PREFIX) :].strip()
    if not fname or "/" in fname or "\\" in fname or not _SAFE_MEDIA_FILENAME_RE.match(fname):
        return False
    ref_recipe = conn.execute(
        "SELECT 1 FROM chef_recipes WHERE image_url = ? LIMIT 1", (url,)
    ).fetchone()
    if ref_recipe is not None:
        return False
    ref_log = conn.execute(
        "SELECT 1 FROM chef_cook_logs WHERE photo_url = ? LIMIT 1", (url,)
    ).fetchone()
    if ref_log is not None:
        return False
    target_root = (media_dir or CHEF_MEDIA_DIR).resolve()
    target = (target_root / fname).resolve()
    if not target.is_relative_to(target_root) or not target.is_file():
        return False
    try:
        target.unlink()
        return True
    except OSError:
        return False


def prune_orphan_chef_media(
    conn: sqlite3.Connection,
    *,
    media_dir: Optional[Path] = None,
    min_age_seconds: float = 120.0,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Remove stale files under CHEF_MEDIA_DIR that are no longer referenced by recipes or cook logs."""
    target_dir = media_dir or CHEF_MEDIA_DIR
    if not target_dir.is_dir():
        return {
            "scanned": 0,
            "referenced": 0,
            "pruned_count": 0,
            "freed_bytes": 0,
            "pruned_files": [],
        }

    referenced: set[str] = set()
    for row in conn.execute(
        "SELECT image_url FROM chef_recipes WHERE image_url LIKE ?",
        (f"{_LOCAL_MEDIA_PREFIX}%",),
    ).fetchall():
        fname = str(row[0] or "")[len(_LOCAL_MEDIA_PREFIX) :].strip()
        if fname:
            referenced.add(fname)
    for row in conn.execute(
        "SELECT photo_url FROM chef_cook_logs WHERE photo_url LIKE ?",
        (f"{_LOCAL_MEDIA_PREFIX}%",),
    ).fetchall():
        fname = str(row[0] or "")[len(_LOCAL_MEDIA_PREFIX) :].strip()
        if fname:
            referenced.add(fname)

    now = time.time()
    scanned = 0
    pruned_files: List[str] = []
    freed_bytes = 0

    for entry in sorted(target_dir.iterdir(), key=lambda p: p.name):
        if not entry.is_file() or entry.suffix.lower() not in _IMAGE_EXTS:
            continue
        scanned += 1
        if entry.name in referenced:
            continue
        try:
            st = entry.stat()
        except OSError:
            continue
        if min_age_seconds > 0 and (now - st.st_mtime) < min_age_seconds:
            continue
        size = int(st.st_size)
        if not dry_run:
            try:
                entry.unlink()
            except OSError:
                continue
        pruned_files.append(entry.name)
        freed_bytes += size

    return {
        "scanned": scanned,
        "referenced": len(referenced),
        "pruned_count": len(pruned_files),
        "freed_bytes": freed_bytes,
        "pruned_files": pruned_files,
    }


def delete_recipe(conn: sqlite3.Connection, recipe_id: int) -> bool:
    from .search_engine import remove_recipe_from_index

    row = conn.execute(
        "SELECT image_url FROM chef_recipes WHERE id = ?", (recipe_id,)
    ).fetchone()
    old_image_url = str(row["image_url"] or "").strip() if row is not None else ""
    cur = conn.execute("DELETE FROM chef_recipes WHERE id = ?", (recipe_id,))
    conn.commit()
    if cur.rowcount > 0:
        if old_image_url.startswith(_LOCAL_MEDIA_PREFIX):
            _maybe_remove_local_media_file(conn, old_image_url)
        try:
            remove_recipe_from_index(conn, recipe_id)
        except Exception:
            pass
    return cur.rowcount > 0


def list_collections(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT c.id, c.name, c.description, c.color, c.created_at,
               COUNT(ci.recipe_id) AS recipe_count
        FROM chef_collections c
        LEFT JOIN chef_collection_items ci ON ci.collection_id = c.id
        GROUP BY c.id
        ORDER BY c.id ASC
        """
    ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "name": str(r["name"]),
            "description": str(r["description"] or ""),
            "color": str(r["color"] or "orange"),
            "recipe_count": int(r["recipe_count"] or 0),
            "created_at": str(r["created_at"]),
        }
        for r in rows
    ]


def create_collection(
    conn: sqlite3.Connection,
    *,
    name: str,
    description: str = "",
    color: str = "orange",
) -> Dict[str, Any]:
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Collection name is required.")
    now_iso = datetime.now(timezone.utc).isoformat()
    existing = conn.execute(
        "SELECT id FROM chef_collections WHERE LOWER(name) = LOWER(?)", (clean_name,)
    ).fetchone()
    if existing is not None:
        cid = int(existing["id"])
    else:
        cur = conn.execute(
            "INSERT INTO chef_collections (name, description, color, created_at) VALUES (?, ?, ?, ?)",
            (clean_name, description.strip(), (color or "orange").strip() or "orange", now_iso),
        )
        conn.commit()
        cid = int(cur.lastrowid)
    for c in list_collections(conn):
        if c["id"] == cid:
            return c
    raise ValueError("Collection could not be loaded.")


def delete_collection(conn: sqlite3.Connection, collection_id: int) -> bool:
    cur = conn.execute("DELETE FROM chef_collections WHERE id = ?", (collection_id,))
    conn.commit()
    return cur.rowcount > 0


def add_recipe_to_collection(conn: sqlite3.Connection, collection_id: int, recipe_id: int) -> List[int]:
    if conn.execute("SELECT 1 FROM chef_collections WHERE id = ?", (collection_id,)).fetchone() is None:
        raise ValueError(f"Collection #{collection_id} not found.")
    if conn.execute("SELECT 1 FROM chef_recipes WHERE id = ?", (recipe_id,)).fetchone() is None:
        raise ValueError(f"Recipe #{recipe_id} not found.")
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "INSERT OR IGNORE INTO chef_collection_items (collection_id, recipe_id, added_at) VALUES (?, ?, ?)",
        (collection_id, recipe_id, now_iso),
    )
    conn.commit()
    return get_recipe_collection_ids(conn, recipe_id)


def remove_recipe_from_collection(conn: sqlite3.Connection, collection_id: int, recipe_id: int) -> List[int]:
    conn.execute(
        "DELETE FROM chef_collection_items WHERE collection_id = ? AND recipe_id = ?",
        (collection_id, recipe_id),
    )
    conn.commit()
    return get_recipe_collection_ids(conn, recipe_id)


def get_recipe_collection_ids(conn: sqlite3.Connection, recipe_id: int) -> List[int]:
    rows = conn.execute(
        "SELECT collection_id FROM chef_collection_items WHERE recipe_id = ? ORDER BY collection_id",
        (recipe_id,),
    ).fetchall()
    return [int(r["collection_id"]) for r in rows]


def toggle_favorite(conn: sqlite3.Connection, recipe_id: int) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT favorite FROM chef_recipes WHERE id = ?", (recipe_id,)).fetchone()
    if row is None:
        return None
    new_fav = 0 if int(row["favorite"] or 0) else 1
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "UPDATE chef_recipes SET favorite = ?, updated_at = ? WHERE id = ?",
        (new_fav, now_iso, recipe_id),
    )
    conn.commit()
    return get_recipe(conn, recipe_id)


def add_cook_log(
    conn: sqlite3.Connection,
    recipe_id: int,
    *,
    rating: Optional[int] = None,
    notes: str = "",
    tweaks: str = "",
    photo_url: str = "",
) -> Optional[Dict[str, Any]]:
    rec = conn.execute("SELECT id, cook_count FROM chef_recipes WHERE id = ?", (recipe_id,)).fetchone()
    if rec is None:
        return None
    now_iso = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """
        INSERT INTO chef_cook_logs (recipe_id, cooked_at, rating, notes, tweaks, photo_url)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (recipe_id, now_iso, rating, notes.strip(), tweaks.strip(), photo_url.strip()),
    )
    if rating is not None:
        conn.execute(
            """
            UPDATE chef_recipes
            SET cook_count = COALESCE(cook_count, 0) + 1,
                last_cooked_at = ?,
                rating = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (now_iso, int(rating), now_iso, recipe_id),
        )
    else:
        conn.execute(
            """
            UPDATE chef_recipes
            SET cook_count = COALESCE(cook_count, 0) + 1,
                last_cooked_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (now_iso, now_iso, recipe_id),
        )
    conn.commit()
    row = conn.execute("SELECT * FROM chef_cook_logs WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _row_to_cook_log(row)


def delete_cook_log(conn: sqlite3.Connection, recipe_id: int, log_id: int) -> bool:
    cur = conn.execute(
        "DELETE FROM chef_cook_logs WHERE id = ? AND recipe_id = ?",
        (log_id, recipe_id),
    )
    conn.commit()
    return cur.rowcount > 0


def list_meal_plan(
    conn: sqlite3.Connection,
    *,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> List[Dict[str, Any]]:
    params: List[Any] = []
    clauses: List[str] = []
    if start_date:
        clauses.append("plan_date >= ?")
        params.append(start_date)
    if end_date:
        clauses.append("plan_date <= ?")
        params.append(end_date)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"SELECT * FROM chef_meal_plan {where} ORDER BY plan_date ASC, id ASC",
        params,
    ).fetchall()

    recipe_ids = {int(r["recipe_id"]) for r in rows if r["recipe_id"] is not None}
    recipe_map: Dict[int, Dict[str, Any]] = {}
    if recipe_ids:
        placeholders = ",".join("?" for _ in recipe_ids)
        for rr in conn.execute(
            f"SELECT * FROM chef_recipes WHERE id IN ({placeholders})",
            sorted(recipe_ids),
        ).fetchall():
            recipe_map[int(rr["id"])] = _row_to_recipe(rr)

    out: List[Dict[str, Any]] = []
    for r in rows:
        rid = int(r["recipe_id"]) if r["recipe_id"] is not None else None
        out.append(
            {
                "id": int(r["id"]),
                "plan_date": str(r["plan_date"]),
                "meal_slot": str(r["meal_slot"] or "dinner"),
                "recipe_id": rid,
                "custom_title": str(r["custom_title"] or ""),
                "servings": int(r["servings"] or 4),
                "prep_reminder_time": str(r["prep_reminder_time"] or ""),
                "prep_reminder_text": str(r["prep_reminder_text"] or ""),
                "notes": str(r["notes"] or ""),
                "created_at": str(r["created_at"]),
                "updated_at": str(r["updated_at"]),
                "recipe": recipe_map.get(rid) if rid is not None else None,
            }
        )
    return out


def create_meal_plan_entry(conn: sqlite3.Connection, payload: Dict[str, Any]) -> Dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    plan_date = str(payload.get("plan_date") or "").strip()
    if not plan_date:
        raise ValueError("plan_date is required (YYYY-MM-DD).")
    rid = payload.get("recipe_id")
    if rid is not None:
        if conn.execute("SELECT 1 FROM chef_recipes WHERE id = ?", (int(rid),)).fetchone() is None:
            raise ValueError(f"Recipe #{rid} not found.")
    cur = conn.execute(
        """
        INSERT INTO chef_meal_plan (
            plan_date, meal_slot, recipe_id, custom_title, servings,
            prep_reminder_time, prep_reminder_text, notes, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            plan_date,
            str(payload.get("meal_slot") or "dinner").strip().lower() or "dinner",
            int(rid) if rid is not None else None,
            str(payload.get("custom_title") or "").strip(),
            max(1, int(payload.get("servings") or 4)),
            str(payload.get("prep_reminder_time") or "").strip(),
            str(payload.get("prep_reminder_text") or "").strip(),
            str(payload.get("notes") or "").strip(),
            now_iso,
            now_iso,
        ),
    )
    conn.commit()
    rows = list_meal_plan(conn)
    for item in rows:
        if item["id"] == int(cur.lastrowid):
            return item
    raise RuntimeError("Inserted meal plan entry not found")


def update_meal_plan_entry(conn: sqlite3.Connection, entry_id: int, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM chef_meal_plan WHERE id = ?", (entry_id,)).fetchone()
    if row is None:
        return None
    merged = dict(row)
    for k, v in updates.items():
        if v is not None:
            merged[k] = v
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        UPDATE chef_meal_plan SET
            plan_date = ?, meal_slot = ?, recipe_id = ?, custom_title = ?,
            servings = ?, prep_reminder_time = ?, prep_reminder_text = ?,
            notes = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            str(merged["plan_date"]),
            str(merged.get("meal_slot") or "dinner").strip().lower(),
            int(merged["recipe_id"]) if merged.get("recipe_id") is not None else None,
            str(merged.get("custom_title") or "").strip(),
            max(1, int(merged.get("servings") or 4)),
            str(merged.get("prep_reminder_time") or "").strip(),
            str(merged.get("prep_reminder_text") or "").strip(),
            str(merged.get("notes") or "").strip(),
            now_iso,
            entry_id,
        ),
    )
    conn.commit()
    for item in list_meal_plan(conn):
        if item["id"] == entry_id:
            return item
    return None


def delete_meal_plan_entry(conn: sqlite3.Connection, entry_id: int) -> bool:
    cur = conn.execute("DELETE FROM chef_meal_plan WHERE id = ?", (entry_id,))
    conn.commit()
    return cur.rowcount > 0


def list_grocery_items(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM chef_grocery_items ORDER BY checked ASC, aisle ASC, item_name ASC, id ASC"
    ).fetchall()
    return [_row_to_grocery(r) for r in rows]


def add_or_merge_grocery_item(
    conn: sqlite3.Connection,
    *,
    item_name: str,
    amount: Optional[float] = None,
    unit: str = "",
    aisle: Optional[str] = None,
    source_recipe_id: Optional[int] = None,
    notes: str = "",
) -> Dict[str, Any]:
    clean_name = re.sub(r"\s+", " ", (item_name or "").strip())
    if not clean_name:
        raise ValueError("Grocery item name is required.")
    norm_name, norm_unit = _normalize_item_key(clean_name, unit)
    target_aisle = classify_aisle(clean_name, aisle)
    now_iso = datetime.now(timezone.utc).isoformat()

    unchecked_rows = conn.execute(
        "SELECT * FROM chef_grocery_items WHERE checked = 0"
    ).fetchall()
    for row in unchecked_rows:
        r_name, r_unit = _normalize_item_key(row["item_name"], row["unit"])
        if r_name == norm_name and r_unit == norm_unit:
            existing_amt = float(row["amount"]) if row["amount"] is not None else None
            if existing_amt is not None and amount is not None:
                new_amt: Optional[float] = round(existing_amt + float(amount), 3)
            elif amount is not None:
                new_amt = round(float(amount), 3)
            else:
                new_amt = existing_amt
            src_ids = _loads_json_list(row["source_recipe_ids_json"])
            src_set = []
            for x in src_ids:
                try:
                    ix = int(x)
                    if ix not in src_set:
                        src_set.append(ix)
                except (TypeError, ValueError):
                    pass
            if source_recipe_id is not None and int(source_recipe_id) not in src_set:
                src_set.append(int(source_recipe_id))
            merged_notes = str(row["notes"] or "").strip()
            if notes.strip() and notes.strip() not in merged_notes:
                merged_notes = f"{merged_notes}; {notes.strip()}".strip("; ")
            conn.execute(
                """
                UPDATE chef_grocery_items
                SET amount = ?, source_recipe_ids_json = ?, notes = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_amt, json.dumps(src_set), merged_notes, now_iso, row["id"]),
            )
            conn.commit()
            updated = conn.execute(
                "SELECT * FROM chef_grocery_items WHERE id = ?", (row["id"],)
            ).fetchone()
            return _row_to_grocery(updated)

    src_list = [int(source_recipe_id)] if source_recipe_id is not None else []
    amt_val = round(float(amount), 3) if amount is not None else None
    cur = conn.execute(
        """
        INSERT INTO chef_grocery_items (
            item_name, amount, unit, aisle, checked, source_recipe_ids_json, notes, created_at, updated_at
        ) VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?)
        """,
        (clean_name, amt_val, norm_unit, target_aisle, json.dumps(src_list), notes.strip(), now_iso, now_iso),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM chef_grocery_items WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _row_to_grocery(row)


def update_grocery_item(conn: sqlite3.Connection, item_id: int, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM chef_grocery_items WHERE id = ?", (item_id,)).fetchone()
    if row is None:
        return None
    merged = dict(row)
    for k, v in updates.items():
        if v is not None:
            merged[k] = v
    now_iso = datetime.now(timezone.utc).isoformat()
    clean_name = str(merged["item_name"]).strip() or str(row["item_name"])
    target_aisle = classify_aisle(clean_name, str(merged.get("aisle") or "Other"))
    conn.execute(
        """
        UPDATE chef_grocery_items
        SET item_name = ?, amount = ?, unit = ?, aisle = ?, checked = ?, notes = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            clean_name,
            float(merged["amount"]) if merged.get("amount") is not None else None,
            str(merged.get("unit") or "").strip(),
            target_aisle,
            1 if merged.get("checked") else 0,
            str(merged.get("notes") or "").strip(),
            now_iso,
            item_id,
        ),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM chef_grocery_items WHERE id = ?", (item_id,)).fetchone()
    return _row_to_grocery(updated)


def delete_grocery_item(conn: sqlite3.Connection, item_id: int) -> bool:
    cur = conn.execute("DELETE FROM chef_grocery_items WHERE id = ?", (item_id,))
    conn.commit()
    return cur.rowcount > 0


def clear_checked_groceries(conn: sqlite3.Connection) -> int:
    cur = conn.execute("DELETE FROM chef_grocery_items WHERE checked = 1")
    conn.commit()
    return int(cur.rowcount or 0)


def add_recipe_to_grocery_list(
    conn: sqlite3.Connection,
    recipe_id: int,
    *,
    target_servings: Optional[int] = None,
) -> Dict[str, Any]:
    rec = get_recipe(conn, recipe_id)
    if rec is None:
        raise ValueError(f"Recipe #{recipe_id} not found.")
    base_servings = max(1, int(rec["servings"] or 4))
    desired = max(1, int(target_servings or base_servings))
    scale = desired / base_servings

    added = 0
    for ing in rec["ingredients"]:
        amt = ing.get("amount")
        scaled_amt = round(float(amt) * scale, 2) if amt is not None else None
        add_or_merge_grocery_item(
            conn,
            item_name=ing["item"],
            amount=scaled_amt,
            unit=ing.get("unit") or "",
            aisle=ing.get("aisle"),
            source_recipe_id=recipe_id,
        )
        added += 1
    return {
        "added_count": added,
        "recipe_id": recipe_id,
        "recipe_title": rec["title"],
        "servings": desired,
        "items": list_grocery_items(conn),
    }


def sync_meal_plan_to_grocery_list(
    conn: sqlite3.Connection,
    *,
    start_date: str,
    end_date: str,
    clear_checked_first: bool = False,
) -> Dict[str, Any]:
    if clear_checked_first:
        clear_checked_groceries(conn)
    entries = list_meal_plan(conn, start_date=start_date, end_date=end_date)
    recipes_processed = 0
    ingredients_added = 0
    for entry in entries:
        rid = entry.get("recipe_id")
        if rid is None or entry.get("recipe") is None:
            continue
        res = add_recipe_to_grocery_list(
            conn,
            int(rid),
            target_servings=int(entry.get("servings") or 4),
        )
        recipes_processed += 1
        ingredients_added += int(res["added_count"])
    return {
        "recipes_processed": recipes_processed,
        "ingredients_added": ingredients_added,
        "items": list_grocery_items(conn),
    }


def format_grocery_list_for_telegram(conn: sqlite3.Connection) -> str:
    items = [it for it in list_grocery_items(conn) if not it["checked"]]
    if not items:
        return "🛒 Chef Grocery List is empty (nothing unchecked)."
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for it in items:
        grouped.setdefault(it["aisle"] or "Other", []).append(it)

    lines = [f"🛒 Chef Grocery List ({len(items)} items)", ""]
    for aisle in VALID_AISLES:
        bucket = grouped.get(aisle)
        if not bucket:
            continue
        lines.append(f"• {aisle}")
        for it in bucket:
            qty_parts = []
            if it["amount"] is not None:
                amt = it["amount"]
                qty_parts.append(str(int(amt)) if float(amt).is_integer() else f"{amt:g}")
            if it["unit"]:
                qty_parts.append(it["unit"])
            prefix = f"{' '.join(qty_parts)} " if qty_parts else ""
            lines.append(f"  [ ] {prefix}{it['item_name']}")
        lines.append("")
    return "\n".join(lines).strip()
