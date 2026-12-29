from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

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
    "chicken breast",
    "chicken thighs",
    "ground beef",
    "eggs",
    "milk",
    "butter",
    "unsalted butter",
    "heavy cream",
    "sour cream",
    "cream cheese",
    "parmesan",
    "parmigiano-reggiano",
    "cheddar cheese",
    "mozzarella",
    "olive oil",
    "vegetable oil",
    "kosher salt",
    "salt",
    "black pepper",
    "garlic",
    "yellow onion",
    "onion",
    "lemon",
    "all-purpose flour",
    "sugar",
    "brown sugar",
    "cornstarch",
    "baking powder",
    "baking soda",
    "bread crumbs",
    "pasta",
    "white rice",
    "canned tomatoes",
    "tomato paste",
    "chicken stock",
    "beef stock",
    "soy sauce",
    "dijon mustard",
    "worcestershire sauce",
    "honey",
    "balsamic vinegar",
    "apple cider vinegar",
    "white vinegar",
    "mayonnaise",
    "ketchup",
    "paprika",
    "cumin",
    "chili powder",
    "dried oregano",
    "dried thyme",
    "italian seasoning",
    "garlic powder",
    "onion powder",
    "red pepper flakes",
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

                CREATE TABLE IF NOT EXISTS chef_youtube_channels (
                    channel_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    handle TEXT NOT NULL DEFAULT '',
                    style TEXT NOT NULL DEFAULT 'General',
                    description TEXT NOT NULL DEFAULT '',
                    added_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chef_saved_videos (
                    video_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    channel_id TEXT NOT NULL DEFAULT '',
                    channel_name TEXT NOT NULL DEFAULT '',
                    style TEXT NOT NULL DEFAULT 'General',
                    thumbnail_url TEXT NOT NULL DEFAULT '',
                    video_url TEXT NOT NULL,
                    published_at TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    recipe_id INTEGER,
                    saved_at TEXT NOT NULL,
                    FOREIGN KEY (recipe_id) REFERENCES chef_recipes(id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS chef_guides (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    slug TEXT NOT NULL UNIQUE,
                    title TEXT NOT NULL,
                    track TEXT NOT NULL DEFAULT 'Heat & Methods',
                    difficulty TEXT NOT NULL DEFAULT 'Foundation',
                    read_minutes INTEGER NOT NULL DEFAULT 4,
                    summary TEXT NOT NULL DEFAULT '',
                    why_it_works TEXT NOT NULL DEFAULT '',
                    steps_json TEXT NOT NULL DEFAULT '[]',
                    mistakes_json TEXT NOT NULL DEFAULT '[]',
                    keywords_json TEXT NOT NULL DEFAULT '[]',
                    video_url TEXT NOT NULL DEFAULT '',
                    video_title TEXT NOT NULL DEFAULT '',
                    favorite INTEGER NOT NULL DEFAULT 0,
                    is_custom INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_chef_guides_track ON chef_guides(track, favorite DESC, title);

                CREATE TABLE IF NOT EXISTS chef_pantry_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    item_name TEXT NOT NULL,
                    amount REAL,
                    unit TEXT NOT NULL DEFAULT '',
                    location TEXT NOT NULL DEFAULT 'Fridge',
                    aisle TEXT NOT NULL DEFAULT 'Other',
                    expires_on TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_chef_pantry_loc ON chef_pantry_items(location, expires_on, item_name);

                CREATE TABLE IF NOT EXISTS chef_barcode_cache (
                    barcode TEXT PRIMARY KEY,
                    item_name TEXT NOT NULL,
                    brand TEXT NOT NULL DEFAULT '',
                    amount REAL,
                    unit TEXT NOT NULL DEFAULT '',
                    aisle TEXT NOT NULL DEFAULT 'Other',
                    location TEXT NOT NULL DEFAULT 'Pantry',
                    image_url TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT 'manual',
                    updated_at TEXT NOT NULL
                );
                """
            )

            cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(chef_recipes)").fetchall()}
            if "source_domain" not in cols:
                conn.execute("ALTER TABLE chef_recipes ADD COLUMN source_domain TEXT NOT NULL DEFAULT ''")
            if "video_url" not in cols:
                conn.execute("ALTER TABLE chef_recipes ADD COLUMN video_url TEXT NOT NULL DEFAULT ''")

            plan_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(chef_meal_plan)").fetchall()}
            if "status" not in plan_cols:
                conn.execute("ALTER TABLE chef_meal_plan ADD COLUMN status TEXT NOT NULL DEFAULT 'active'")
            if "use_first" not in plan_cols:
                conn.execute("ALTER TABLE chef_meal_plan ADD COLUMN use_first INTEGER NOT NULL DEFAULT 0")
            if "groceries_synced_at" not in plan_cols:
                conn.execute("ALTER TABLE chef_meal_plan ADD COLUMN groceries_synced_at TEXT")
            if "cooked_at" not in plan_cols:
                conn.execute("ALTER TABLE chef_meal_plan ADD COLUMN cooked_at TEXT")

            pantry_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(chef_pantry_items)").fetchall()}
            for col_name, col_def in (
                ("category", "TEXT NOT NULL DEFAULT ''"),
                ("barcode", "TEXT NOT NULL DEFAULT ''"),
                ("serving_size", "TEXT NOT NULL DEFAULT ''"),
                ("calories", "REAL"),
                ("protein_g", "REAL"),
                ("carbs_g", "REAL"),
                ("fat_g", "REAL"),
                ("fiber_g", "REAL"),
                ("sugar_g", "REAL"),
                ("sodium_mg", "REAL"),
                ("nutrition_source", "TEXT NOT NULL DEFAULT ''"),
                ("canonical_ingredient", "TEXT NOT NULL DEFAULT ''"),
                ("is_cooking_ingredient", "INTEGER NOT NULL DEFAULT 1"),
            ):
                if col_name not in pantry_cols:
                    conn.execute(f"ALTER TABLE chef_pantry_items ADD COLUMN {col_name} {col_def}")

            bc_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(chef_barcode_cache)").fetchall()}
            for col_name, col_def in (
                ("category", "TEXT NOT NULL DEFAULT ''"),
                ("serving_size", "TEXT NOT NULL DEFAULT ''"),
                ("calories", "REAL"),
                ("protein_g", "REAL"),
                ("carbs_g", "REAL"),
                ("fat_g", "REAL"),
                ("fiber_g", "REAL"),
                ("sugar_g", "REAL"),
                ("sodium_mg", "REAL"),
                ("nutrition_source", "TEXT NOT NULL DEFAULT ''"),
            ):
                if col_name not in bc_cols:
                    conn.execute(f"ALTER TABLE chef_barcode_cache ADD COLUMN {col_name} {col_def}")

            # Idempotent backfill for existing pantry rows missing category
            uncat_rows = conn.execute(
                "SELECT id, item_name, aisle FROM chef_pantry_items WHERE category IS NULL OR category = ''"
            ).fetchall()
            for ur in uncat_rows:
                cat = classify_pantry_category(str(ur["item_name"] or ""), aisle=str(ur["aisle"] or ""))
                conn.execute("UPDATE chef_pantry_items SET category = ? WHERE id = ?", (cat, int(ur["id"])))

            # Idempotent backfill for existing pantry rows missing canonical_ingredient
            unnorm_rows = conn.execute(
                "SELECT id, item_name, category FROM chef_pantry_items WHERE canonical_ingredient IS NULL OR canonical_ingredient = ''"
            ).fetchall()
            if unnorm_rows:
                from .pantry_matching import normalize_pantry_item

                for ur in unnorm_rows:
                    canon, is_cook = normalize_pantry_item(
                        str(ur["item_name"] or ""),
                        str(ur["category"] or ""),
                    )
                    conn.execute(
                        "UPDATE chef_pantry_items SET canonical_ingredient = ?, is_cooking_ingredient = ? WHERE id = ?",
                        (canon, 1 if is_cook else 0, int(ur["id"])),
                    )

            conn.executescript(
                """
                CREATE INDEX IF NOT EXISTS idx_chef_recipes_cal ON chef_recipes(calories, protein_g);
                CREATE INDEX IF NOT EXISTS idx_chef_recipes_source ON chef_recipes(source_domain);
                CREATE INDEX IF NOT EXISTS idx_chef_recipes_cuisine ON chef_recipes(cuisine);
                CREATE INDEX IF NOT EXISTS idx_chef_recipes_type ON chef_recipes(source_type);
                CREATE INDEX IF NOT EXISTS idx_chef_plan_status ON chef_meal_plan(status, use_first DESC, plan_date);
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

            school_ch_seeded = conn.execute(
                "SELECT value FROM chef_settings WHERE key = 'chef_school_channels_seeded'"
            ).fetchone()
            if school_ch_seeded is None:
                from .school import DEFAULT_CHEF_YOUTUBE_CHANNELS

                now_ch = datetime.now(timezone.utc).isoformat()
                for cid, cname, chandle, cstyle, cdesc in DEFAULT_CHEF_YOUTUBE_CHANNELS:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO chef_youtube_channels (
                            channel_id, name, handle, style, description, added_at
                        ) VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (cid, cname, chandle, cstyle, cdesc, now_ch),
                    )
                conn.execute(
                    "INSERT OR IGNORE INTO chef_settings (key, value) VALUES ('chef_school_channels_seeded', 'true')"
                )

            school_guides_seeded = conn.execute(
                "SELECT value FROM chef_settings WHERE key = 'chef_school_guides_seeded'"
            ).fetchone()
            if school_guides_seeded is None:
                from .school import SEED_CHEF_GUIDES

                now_g = datetime.now(timezone.utc).isoformat()
                for g in SEED_CHEF_GUIDES:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO chef_guides (
                            slug, title, track, difficulty, read_minutes, summary, why_it_works,
                            steps_json, mistakes_json, keywords_json, video_url, video_title,
                            favorite, is_custom, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?)
                        """,
                        (
                            g["slug"],
                            g["title"],
                            g["track"],
                            g["difficulty"],
                            int(g.get("read_minutes") or 4),
                            g.get("summary") or "",
                            g.get("why_it_works") or "",
                            json.dumps(g.get("steps") or []),
                            json.dumps(g.get("mistakes") or []),
                            json.dumps(g.get("keywords") or []),
                            g.get("video_url") or "",
                            g.get("video_title") or "",
                            now_g,
                            now_g,
                        ),
                    )
                conn.execute(
                    "INSERT OR IGNORE INTO chef_settings (key, value) VALUES ('chef_school_guides_seeded', 'true')"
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
            vts_raw = st.get("video_timestamp_sec")
            vts = max(0, int(vts_raw)) if vts_raw is not None and vts_raw != "" else None
            steps.append(
                {
                    "step_num": int(st.get("step_num") or idx),
                    "instruction": inst,
                    "duration_sec": dur,
                    "tip": str(st.get("tip") or "").strip(),
                    "video_timestamp_sec": vts,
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
                    "video_timestamp_sec": None,
                }
            )

    prep_min = int(row["prep_minutes"] or 0)
    cook_min = int(row["cook_minutes"] or 0)
    src_type = str(row["source_type"] or "manual")
    src_url = str(row["source_url"] or "")
    vid_url = str(row["video_url"] or "") if "video_url" in row.keys() else ""
    if not vid_url and src_type == "youtube" and src_url:
        vid_url = src_url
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
        "source_type": src_type,
        "source_url": src_url,
        "source_domain": str(row["source_domain"] or "") if "source_domain" in row.keys() else "",
        "video_url": vid_url,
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

# Re-export cohesive submodules for backwards compatibility
from .db_recipes import (  # noqa: E402,F401
    _maybe_remove_local_media_file,
    _normalize_recipe_ingredients_and_steps,
    _sql_like_pattern,
    add_cook_log,
    add_recipe_to_collection,
    bulk_create_recipes,
    create_collection,
    create_recipe,
    delete_collection,
    delete_cook_log,
    delete_recipe,
    get_recipe,
    get_recipe_collection_ids,
    list_collections,
    list_recipes,
    prune_orphan_chef_media,
    remove_recipe_from_collection,
    toggle_favorite,
    update_recipe,
)
from .db_meal_grocery import (  # noqa: E402,F401
    _hydrate_meal_plan_rows,
    add_or_merge_grocery_item,
    add_recipe_to_grocery_list,
    clear_checked_groceries,
    create_meal_plan_entry,
    delete_grocery_item,
    delete_meal_plan_entry,
    format_grocery_list_for_telegram,
    format_hopper_for_telegram,
    get_dinner_hopper,
    list_grocery_items,
    list_meal_plan,
    mark_hopper_entry_cooked,
    readd_hopper_entry,
    sync_hopper_to_grocery_list,
    sync_meal_plan_to_grocery_list,
    update_grocery_item,
    update_meal_plan_entry,
)
from .db_pantry import (  # noqa: E402,F401
    VALID_PANTRY_CATEGORIES,
    VALID_PANTRY_LOCATIONS,
    _MICRO_STAPLES,
    _NUTRITION_FIELDS,
    _PANTRY_AISLE_TO_CAT,
    _PANTRY_CATEGORY_RULES,
    _PREP_STOPWORDS,
    _UNIT_ALIAS_MAP,
    _clean_ingredient_tokens,
    _compute_expiry_meta,
    _opt_float,
    _row_to_barcode_cache,
    _row_to_pantry_item,
    add_or_merge_pantry_item,
    classify_pantry_category,
    deduct_recipe_from_pantry,
    delete_pantry_item,
    get_cached_barcode,
    infer_default_expiry_date,
    infer_pantry_location,
    list_pantry_items,
    move_checked_groceries_to_pantry,
    normalize_all_pantry_items,
    normalize_barcode,
    parse_product_quantity,
    update_pantry_item,
    upsert_cached_barcode,
)
