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
        vts_raw = st.get("video_timestamp_sec")
        vts = max(0, int(vts_raw)) if vts_raw is not None and vts_raw != "" else None
        steps_clean.append(
            {
                "step_num": idx,
                "instruction": inst,
                "duration_sec": dur,
                "tip": str(st.get("tip") or "").strip(),
                "video_timestamp_sec": vts,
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
    video_val = str(payload.get("video_url") or "").strip()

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
            source_type, source_url, source_domain, video_url, image_url, notes, favorite, rating,
            cook_count, last_cooked_at, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?, ?)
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
            video_val,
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
        vts_raw = st.get("video_timestamp_sec")
        vts = max(0, int(vts_raw)) if vts_raw is not None and vts_raw != "" else None
        steps_clean.append(
            {
                "step_num": idx,
                "instruction": inst,
                "duration_sec": dur,
                "tip": str(st.get("tip") or "").strip(),
                "video_timestamp_sec": vts,
            }
        )

    from .nutrition_engine import clean_image_url, extract_source_domain
    from .search_engine import index_single_recipe

    subtitle_val = str(merged.get("subtitle") or "").strip()
    src_url = str(merged.get("source_url") or "").strip()
    src_domain = str(merged.get("source_domain") or "").strip().lower() or extract_source_domain(src_url, subtitle_val)
    old_image_url = str(existing.get("image_url") or "").strip()
    new_image_url = clean_image_url(str(merged.get("image_url") or ""))
    video_val = str(merged.get("video_url") or "").strip()

    conn.execute(
        """
        UPDATE chef_recipes SET
            title = ?, subtitle = ?, description = ?, cuisine = ?, category = ?,
            servings = ?, prep_minutes = ?, cook_minutes = ?,
            ingredients_json = ?, steps_json = ?, tags_json = ?, equipment_json = ?,
            calories = ?, protein_g = ?, carbs_g = ?, fat_g = ?,
            source_type = ?, source_url = ?, source_domain = ?, video_url = ?, image_url = ?, notes = ?,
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
            video_val,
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
    auto_complete_hopper: bool = True,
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
    if auto_complete_hopper:
        conn.execute(
            """
            UPDATE chef_meal_plan
            SET status = 'cooked', cooked_at = ?, updated_at = ?
            WHERE recipe_id = ? AND status = 'active'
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


def _hydrate_meal_plan_rows(conn: sqlite3.Connection, rows: List[sqlite3.Row]) -> List[Dict[str, Any]]:
    recipe_ids = {int(r["recipe_id"]) for r in rows if r["recipe_id"] is not None}
    recipe_map: Dict[int, Dict[str, Any]] = {}
    if recipe_ids:
        placeholders = ",".join("?" for _ in recipe_ids)
        for rr in conn.execute(
            f"SELECT * FROM chef_recipes WHERE id IN ({placeholders})",
            sorted(recipe_ids),
        ).fetchall():
            recipe_map[int(rr["id"])] = _row_to_recipe(rr)

    row_keys = set(rows[0].keys()) if rows else set()
    out: List[Dict[str, Any]] = []
    for r in rows:
        rid = int(r["recipe_id"]) if r["recipe_id"] is not None else None
        out.append(
            {
                "id": int(r["id"]),
                "plan_date": str(r["plan_date"] or ""),
                "meal_slot": str(r["meal_slot"] or "dinner"),
                "recipe_id": rid,
                "custom_title": str(r["custom_title"] or ""),
                "servings": int(r["servings"] or 4),
                "prep_reminder_time": str(r["prep_reminder_time"] or ""),
                "prep_reminder_text": str(r["prep_reminder_text"] or ""),
                "notes": str(r["notes"] or ""),
                "status": str(r["status"] or "active") if "status" in row_keys else "active",
                "use_first": bool(r["use_first"]) if "use_first" in row_keys else False,
                "groceries_synced_at": r["groceries_synced_at"] if "groceries_synced_at" in row_keys else None,
                "cooked_at": r["cooked_at"] if "cooked_at" in row_keys else None,
                "created_at": str(r["created_at"]),
                "updated_at": str(r["updated_at"]),
                "recipe": recipe_map.get(rid) if rid is not None else None,
            }
        )
    return out


def list_meal_plan(
    conn: sqlite3.Connection,
    *,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    status: Optional[str] = None,
) -> List[Dict[str, Any]]:
    params: List[Any] = []
    clauses: List[str] = []
    if start_date:
        clauses.append("plan_date >= ?")
        params.append(start_date)
    if end_date:
        clauses.append("plan_date <= ?")
        params.append(end_date)
    if status:
        clauses.append("status = ?")
        params.append(status)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"SELECT * FROM chef_meal_plan {where} ORDER BY plan_date ASC, id ASC",
        params,
    ).fetchall()
    return _hydrate_meal_plan_rows(conn, rows)


def create_meal_plan_entry(conn: sqlite3.Connection, payload: Dict[str, Any]) -> Dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    plan_date = str(payload.get("plan_date") or "").strip()
    rid = payload.get("recipe_id")
    custom_title = str(payload.get("custom_title") or "").strip()
    if rid is None and not custom_title:
        raise ValueError("Either recipe_id or custom_title is required.")
    if rid is not None:
        if conn.execute("SELECT 1 FROM chef_recipes WHERE id = ?", (int(rid),)).fetchone() is None:
            raise ValueError(f"Recipe #{rid} not found.")
    status = str(payload.get("status") or "active").strip().lower()
    if status not in ("active", "cooked"):
        status = "active"
    use_first = 1 if payload.get("use_first") else 0
    cooked_at = payload.get("cooked_at") or (now_iso if status == "cooked" else None)
    cur = conn.execute(
        """
        INSERT INTO chef_meal_plan (
            plan_date, meal_slot, recipe_id, custom_title, servings,
            prep_reminder_time, prep_reminder_text, notes,
            status, use_first, groceries_synced_at, cooked_at,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            plan_date,
            str(payload.get("meal_slot") or "dinner").strip().lower() or "dinner",
            int(rid) if rid is not None else None,
            custom_title,
            max(1, int(payload.get("servings") or 4)),
            str(payload.get("prep_reminder_time") or "").strip(),
            str(payload.get("prep_reminder_text") or "").strip(),
            str(payload.get("notes") or "").strip(),
            status,
            use_first,
            payload.get("groceries_synced_at"),
            cooked_at,
            now_iso,
            now_iso,
        ),
    )
    conn.commit()
    rows = _hydrate_meal_plan_rows(
        conn,
        conn.execute("SELECT * FROM chef_meal_plan WHERE id = ?", (int(cur.lastrowid),)).fetchall(),
    )
    if rows:
        return rows[0]
    raise RuntimeError("Inserted meal plan entry not found")


def update_meal_plan_entry(conn: sqlite3.Connection, entry_id: int, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM chef_meal_plan WHERE id = ?", (entry_id,)).fetchone()
    if row is None:
        return None
    merged = dict(row)
    nullable_fields = {"groceries_synced_at", "cooked_at", "recipe_id"}
    for k, v in updates.items():
        if k in nullable_fields or v is not None:
            merged[k] = v
    now_iso = datetime.now(timezone.utc).isoformat()
    status = str(merged.get("status") or "active").strip().lower()
    if status not in ("active", "cooked"):
        status = "active"
    cooked_at = merged.get("cooked_at")
    if "status" in updates and status == "cooked" and not cooked_at:
        cooked_at = now_iso
    elif "status" in updates and status == "active" and "cooked_at" not in updates:
        cooked_at = None
    conn.execute(
        """
        UPDATE chef_meal_plan SET
            plan_date = ?, meal_slot = ?, recipe_id = ?, custom_title = ?,
            servings = ?, prep_reminder_time = ?, prep_reminder_text = ?,
            notes = ?, status = ?, use_first = ?, groceries_synced_at = ?,
            cooked_at = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            str(merged.get("plan_date") or "").strip(),
            str(merged.get("meal_slot") or "dinner").strip().lower(),
            int(merged["recipe_id"]) if merged.get("recipe_id") is not None else None,
            str(merged.get("custom_title") or "").strip(),
            max(1, int(merged.get("servings") or 4)),
            str(merged.get("prep_reminder_time") or "").strip(),
            str(merged.get("prep_reminder_text") or "").strip(),
            str(merged.get("notes") or "").strip(),
            status,
            1 if merged.get("use_first") else 0,
            merged.get("groceries_synced_at"),
            cooked_at,
            now_iso,
            entry_id,
        ),
    )
    conn.commit()
    rows = _hydrate_meal_plan_rows(
        conn,
        conn.execute("SELECT * FROM chef_meal_plan WHERE id = ?", (entry_id,)).fetchall(),
    )
    return rows[0] if rows else None


def delete_meal_plan_entry(conn: sqlite3.Connection, entry_id: int) -> bool:
    cur = conn.execute("DELETE FROM chef_meal_plan WHERE id = ?", (entry_id,))
    conn.commit()
    return cur.rowcount > 0


def get_dinner_hopper(conn: sqlite3.Connection) -> Dict[str, Any]:
    active_rows = conn.execute(
        """
        SELECT * FROM chef_meal_plan
        WHERE status = 'active'
        ORDER BY use_first DESC,
                 CASE WHEN plan_date != '' THEN 0 ELSE 1 END ASC,
                 plan_date ASC,
                 id DESC
        """
    ).fetchall()
    active = _hydrate_meal_plan_rows(conn, active_rows)

    cooked_rows = conn.execute(
        """
        SELECT * FROM chef_meal_plan
        WHERE status = 'cooked'
        ORDER BY COALESCE(cooked_at, updated_at) DESC, id DESC
        LIMIT 12
        """
    ).fetchall()
    cooked_recent = _hydrate_meal_plan_rows(conn, cooked_rows)

    active_recipe_ids = {int(it["recipe_id"]) for it in active if it.get("recipe_id") is not None}
    rotation_rows = conn.execute(
        """
        SELECT * FROM chef_recipes
        WHERE favorite = 1 OR COALESCE(cook_count, 0) > 0
        ORDER BY favorite DESC, COALESCE(cook_count, 0) DESC, COALESCE(rating, 0) DESC, updated_at DESC
        LIMIT 30
        """
    ).fetchall()
    rotation = [_row_to_recipe(r) for r in rotation_rows if int(r["id"]) not in active_recipe_ids]
    if len(rotation) < 6:
        seen_ids = active_recipe_ids | {int(r["id"]) for r in rotation}
        fallback_rows = conn.execute(
            """
            SELECT * FROM chef_recipes
            WHERE source_type != 'dataset'
            ORDER BY favorite DESC, COALESCE(rating, 0) DESC, updated_at DESC
            LIMIT 24
            """
        ).fetchall()
        for r in fallback_rows:
            if int(r["id"]) not in seen_ids:
                rotation.append(_row_to_recipe(r))
                seen_ids.add(int(r["id"]))
            if len(rotation) >= 12:
                break
    rotation = rotation[:12]

    unsynced_count = sum(
        1 for it in active if it.get("recipe_id") is not None and not it.get("groceries_synced_at")
    )
    pinned_count = sum(1 for it in active if bool(str(it.get("plan_date") or "").strip()))
    return {
        "active": active,
        "cooked_recent": cooked_recent,
        "rotation": rotation,
        "unsynced_count": unsynced_count,
        "pinned_count": pinned_count,
    }


def mark_hopper_entry_cooked(
    conn: sqlite3.Connection,
    entry_id: int,
    *,
    log_cook: bool = True,
) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM chef_meal_plan WHERE id = ?", (entry_id,)).fetchone()
    if row is None:
        return None
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        UPDATE chef_meal_plan
        SET status = 'cooked', cooked_at = ?, updated_at = ?
        WHERE id = ?
        """,
        (now_iso, now_iso, entry_id),
    )
    conn.commit()
    if log_cook and row["recipe_id"] is not None:
        add_cook_log(
            conn,
            int(row["recipe_id"]),
            notes="Cooked from Dinner Hopper",
            auto_complete_hopper=False,
        )
    rows = _hydrate_meal_plan_rows(
        conn,
        conn.execute("SELECT * FROM chef_meal_plan WHERE id = ?", (entry_id,)).fetchall(),
    )
    return rows[0] if rows else None


def readd_hopper_entry(conn: sqlite3.Connection, entry_id: int) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM chef_meal_plan WHERE id = ?", (entry_id,)).fetchone()
    if row is None:
        return None
    rid = int(row["recipe_id"]) if row["recipe_id"] is not None else None
    if rid is not None:
        if conn.execute("SELECT 1 FROM chef_recipes WHERE id = ?", (rid,)).fetchone() is None:
            rid = None
    return create_meal_plan_entry(
        conn,
        {
            "plan_date": "",
            "meal_slot": str(row["meal_slot"] or "dinner"),
            "recipe_id": rid,
            "custom_title": str(row["custom_title"] or ""),
            "servings": int(row["servings"] or 4),
            "notes": str(row["notes"] or ""),
            "status": "active",
            "use_first": False,
        },
    )


def sync_hopper_to_grocery_list(
    conn: sqlite3.Connection,
    *,
    entry_ids: Optional[List[int]] = None,
    force_all: bool = False,
    clear_checked_first: bool = False,
) -> Dict[str, Any]:
    if clear_checked_first:
        clear_checked_groceries(conn)
    active_rows = conn.execute(
        "SELECT * FROM chef_meal_plan WHERE status = 'active' ORDER BY use_first DESC, id ASC"
    ).fetchall()
    active_entries = _hydrate_meal_plan_rows(conn, active_rows)

    skipped_already_synced = 0
    if entry_ids:
        wanted = {int(eid) for eid in entry_ids}
        candidates = [it for it in active_entries if int(it["id"]) in wanted]
    elif force_all:
        candidates = active_entries
    else:
        candidates = []
        for it in active_entries:
            if it.get("groceries_synced_at"):
                if it.get("recipe_id") is not None:
                    skipped_already_synced += 1
            else:
                candidates.append(it)

    now_iso = datetime.now(timezone.utc).isoformat()
    recipes_processed = 0
    entries_synced = 0
    skipped_custom = 0
    ingredients_added = 0

    for entry in candidates:
        rid = entry.get("recipe_id")
        if rid is None or entry.get("recipe") is None:
            skipped_custom += 1
            continue
        res = add_recipe_to_grocery_list(
            conn,
            int(rid),
            target_servings=int(entry.get("servings") or 4),
        )
        conn.execute(
            "UPDATE chef_meal_plan SET groceries_synced_at = ?, updated_at = ? WHERE id = ?",
            (now_iso, now_iso, int(entry["id"])),
        )
        recipes_processed += 1
        entries_synced += 1
        ingredients_added += int(res["added_count"])

    conn.commit()
    return {
        "recipes_processed": recipes_processed,
        "entries_synced": entries_synced,
        "skipped_already_synced": skipped_already_synced,
        "skipped_custom": skipped_custom,
        "ingredients_added": ingredients_added,
        "items": list_grocery_items(conn),
    }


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
    missing_only: bool = False,
) -> Dict[str, Any]:
    rec = get_recipe(conn, recipe_id)
    if rec is None:
        raise ValueError(f"Recipe #{recipe_id} not found.")
    base_servings = max(1, int(rec["servings"] or 4))
    desired = max(1, int(target_servings or base_servings))
    scale = desired / base_servings

    statuses: List[Optional[str]] = [None] * len(rec["ingredients"])
    if missing_only:
        from .pantry_matching import evaluate_recipe_pantry

        check = evaluate_recipe_pantry(conn, rec, include_pantry=True, include_staples=True)
        # Map check entries in order (skipping empty-item rows in same way)
        check_idx = 0
        for i, ing in enumerate(rec["ingredients"]):
            item_text = str(ing.get("item") or "").strip()
            if not item_text:
                continue
            if check_idx < len(check["ingredients"]):
                statuses[i] = str(check["ingredients"][check_idx].get("status") or "missing")
                check_idx += 1

    added = 0
    skipped_pantry = 0
    for i, ing in enumerate(rec["ingredients"]):
        if missing_only and statuses[i] in ("pantry", "staple"):
            skipped_pantry += 1
            continue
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
        "skipped_pantry_count": skipped_pantry,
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


def format_hopper_for_telegram(conn: sqlite3.Connection) -> str:
    hopper = get_dinner_hopper(conn)
    active = hopper.get("active") or []
    if not active:
        return "🍽️ Dinner Hopper is empty — add some dinners in Chef first!"

    lines = [f"🍽️ Tonight's Dinner Hopper ({len(active)} stocked)", ""]
    for item in active:
        rec = item.get("recipe")
        title = (rec or {}).get("title") or item.get("custom_title") or "Dinner"
        prefix = "🔥 [USE FIRST] " if item.get("use_first") else "• "
        meta_parts = []
        if rec and rec.get("total_minutes"):
            meta_parts.append(f"{rec['total_minutes']}m")
        meta_parts.append(f"{int(item.get('servings') or 4)} srv")
        if item.get("plan_date"):
            meta_parts.append(f"📌 {item['plan_date']}")
        if item.get("groceries_synced_at"):
            meta_parts.append("✓ groceries")
        meta = f" ({' · '.join(meta_parts)})" if meta_parts else ""
        lines.append(f"{prefix}{title}{meta}")
    return "\n".join(lines).strip()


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
    target_aisle = classify_aisle(clean_name, aisle)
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
    clean_aisle = (aisle or "").strip() or classify_aisle(item_name)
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
    norm_name, norm_unit = _normalize_item_key(clean_name, unit)
    target_aisle = classify_aisle(clean_name, aisle)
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
        r_name, r_unit = _normalize_item_key(row["item_name"], row["unit"])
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
    target_aisle = classify_aisle(clean_name, str(merged.get("aisle") or row["aisle"] or "Other"))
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
        "grocery_items": list_grocery_items(conn),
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
    recipe = get_recipe(conn, recipe_id)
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
        norm_ing, norm_ing_unit = _normalize_item_key(ing_raw, str(ing.get("unit") or ""))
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
        _, norm_p_unit = _normalize_item_key(str(best_p.get("item_name") or ""), str(best_p.get("unit") or ""))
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
        log_row = add_cook_log(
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
