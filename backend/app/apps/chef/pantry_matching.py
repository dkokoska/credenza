from __future__ import annotations

from functools import lru_cache
import re
import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

_ALPHA_WORD_RE = re.compile(r"[a-z0-9]+")

_PREP_STOPWORDS: Set[str] = {
    "fresh",
    "freshly",
    "chopped",
    "minced",
    "diced",
    "sliced",
    "large",
    "small",
    "medium",
    "boneless",
    "skinless",
    "unsalted",
    "salted",
    "kosher",
    "extra",
    "virgin",
    "ground",
    "grated",
    "shredded",
    "frozen",
    "canned",
    "dried",
    "finely",
    "thinly",
    "roughly",
    "raw",
    "cooked",
    "organic",
    "whole",
    "packed",
    "divided",
    "optional",
    "taste",
    "peeled",
    "seeded",
    "trimmed",
    "halved",
    "quartered",
    "softened",
    "melted",
    "warm",
    "cold",
    "hot",
    "room",
    "temperature",
    "crushed",
    "beaten",
    "plus",
    "more",
    "needed",
    "about",
    "into",
    "with",
    "for",
    "and",
    "the",
    "coarsely",
    "lightly",
    "plain",
    "unsweetened",
    "low",
    "sodium",
    "fat",
    "free",
    "reduced",
    "natural",
    "pure",
    "coarse",
    "fine",
}

_SINGULAR_MAP: Dict[str, str] = {
    "berries": "berry",
    "blueberries": "blueberry",
    "strawberries": "strawberry",
    "raspberries": "raspberry",
    "cherries": "cherry",
    "tomatoes": "tomato",
    "potatoes": "potato",
    "leaves": "leaf",
    "cloves": "clove",
    "thighs": "thigh",
    "breasts": "breast",
    "chops": "chop",
    "fillets": "fillet",
    "mushrooms": "mushroom",
    "shallots": "shallot",
    "scallions": "scallion",
    "onions": "onion",
    "carrots": "carrot",
    "chickpeas": "chickpea",
    "lentils": "lentil",
    "eggs": "egg",
    "shrimps": "shrimp",
    "prawns": "prawn",
    "scallops": "scallop",
    "anchovies": "anchovy",
    "chiles": "chile",
    "chilis": "chili",
    "chilies": "chili",
    "jalapenos": "jalapeno",
    "peppers": "pepper",
    "beans": "bean",
    "noodles": "noodle",
    "chestnuts": "chestnut",
    "olives": "olive",
    "flakes": "flake",
    "spices": "spice",
}

# Explicit bilingual & branded canonical aliases (ordered most-specific first)
_CANONICAL_ALIASES: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"vinaigre\s+balsamique|balsamique|balsamic\s+vinegar"), "balsamic vinegar"),
    (re.compile(r"\bworcestershire\b"), "worcestershire sauce"),
    (re.compile(r"san\s+marzano|crushed\s+tomato|diced\s+tomato|whole\s+peeled\s+tomato"), "canned tomatoes"),
    (re.compile(r"tomato\s+paste"), "tomato paste"),
    (re.compile(r"tomato\s+puree"), "tomato puree"),
    (re.compile(r"pasta\s+sauce|marinara"), "marinara sauce"),
    (re.compile(r"tomato\s+sauce"), "tomato sauce"),
    (re.compile(r"enchilada\s+sauce"), "enchilada sauce"),
    (re.compile(r"buffalo\s+(?:wings?\s+)?sauce"), "buffalo sauce"),
    (re.compile(r"sweet\s+soy\s+sauce"), "sweet soy sauce"),
    (re.compile(r"soy\s+sauce"), "soy sauce"),
    (re.compile(r"\bteriyaki\b"), "teriyaki sauce"),
    (re.compile(r"\bhoisin\b"), "hoisin sauce"),
    (re.compile(r"fish\s+sauce"), "fish sauce"),
    (re.compile(r"\bsalsa\b"), "salsa"),
    (re.compile(r"chipotle.*adobo|\badobo\b"), "chipotle in adobo"),
    (re.compile(r"jalape[nñ]o"), "jalapeno"),
    (re.compile(r"green\s+chil(?:e|i)"), "green chiles"),
    (re.compile(r"water\s+chestnut"), "water chestnuts"),
    (re.compile(r"cream\s+style.*corn|creamed\s+corn|sweet\s+corn\s+cream\s+style"), "creamed corn"),
    (re.compile(r"white\s+corn|sweet\s+corn|whole\s+kernel\s+corn"), "corn"),
    (re.compile(r"green\s+bean"), "green beans"),
    (re.compile(r"chili\s+bean"), "chili beans"),
    (re.compile(r"black\s+bean"), "black beans"),
    (re.compile(r"kidney\s+bean"), "kidney beans"),
    (re.compile(r"chickpea|garbanzo"), "chickpeas"),
    (re.compile(r"peanut\s+butter"), "peanut butter"),
    (re.compile(r"sour\s+cream"), "sour cream"),
    (re.compile(r"cream\s+cheese"), "cream cheese"),
    (re.compile(r"\bcavatappi\b"), "cavatappi pasta"),
    (re.compile(r"\bspaetzle\b"), "spaetzle"),
    (re.compile(r"\bfideos?\b"), "fideo pasta"),
    (re.compile(r"egg\s+noodle"), "egg noodles"),
    (re.compile(r"white\s+rice|sticky.*rice|jasmine\s+rice|basmati\s+rice"), "white rice"),
    (re.compile(r"brown\s+rice"), "brown rice"),
    (re.compile(r"olive\s+oil"), "olive oil"),
    (re.compile(r"(?:sun[\s-]?)?dried\s+tomato"), "sun-dried tomatoes"),
    (re.compile(r"\brelish\b"), "relish"),
    (re.compile(r"\bdijon\b"), "dijon mustard"),
    (re.compile(r"colby\s+jack"), "colby jack cheese"),
    (re.compile(r"\bfeta\b"), "feta cheese"),
    (re.compile(r"\bhavarti\b"), "havarti cheese"),
    (re.compile(r"\bmuen?ster\b"), "muenster cheese"),
    (re.compile(r"parmesan|parmigiano"), "parmesan cheese"),
    (re.compile(r"mozzarella"), "mozzarella cheese"),
    (re.compile(r"\bcheddar\b"), "cheddar cheese"),
)

# Brand / store / packaging phrases stripped when no explicit alias matches
_BRAND_NOISE_PATTERNS: Tuple[str, ...] = (
    r"kirkland\s+signature",
    r"good\s*&\s*gather",
    r"market\s+pantry",
    r"private\s+selection",
    r"great\s+value",
    r"signature\s+select",
    r"trader\s+joe'?s",
    r"world\s+finer\s+foods",
    r"chef\s+boyardee",
    r"town\s+house",
    r"del\s+monte",
    r"la\s+preferida",
    r"la\s+victoria",
    r"red\s+gold",
    r"land\s+o\s+lakes",
    r"best\s+foods",
    r"rays\s+brand",
    r"lea\s*&\s*perrins",
    r"de\s+cecco",
    r"alb[\s-]gold",
    r"extra\s+wide",
    r"extra\s+virgin",
    r"whole\s+kernel",
    r"medium\s+grain",
    r"french\s+style",
    r"reduced\s+fat",
    r"low\s+sodium",
    r"no\s+salt\s+added",
    r"fat\s+free",
    r"made\s+with",
    r"kirkland",
    r"kroger",
    r"meijer",
    r"bush'?s",
    r"campbell'?s",
    r"progresso",
    r"classico",
    r"cento",
    r"pastene",
    r"bertolli",
    r"pace",
    r"embasa",
    r"kikkoman",
    r"bibigo",
    r"momofuku",
    r"zatarain'?s",
    r"kraft",
    r"teigwaren",
    r"lea",
    r"minute",
    r"heinz",
    r"hunt'?s",
    r"mccormick",
    r"goya",
    r"barilla",
    r"rao'?s",
    r"french'?s",
    r"hellmann'?s",
    r"daisy",
    r"tillamook",
    r"sargento",
    r"philadelphia",
    r"kerrygold",
    r"365",
    r"simply",
    r"organic",
    r"natural",
    r"original",
    r"classic",
    r"traditional",
    r"cut",
    r"diced",
    r"sliced",
    r"shredded",
    r"mild",
    r"medium",
    r"brand",
    r"foods",
    r"finer",
    r"world",
)
_BRAND_NOISE_RE = re.compile(
    r"\b(?:" + "|".join(_BRAND_NOISE_PATTERNS) + r")\b",
    re.IGNORECASE,
)

# Ready-to-eat / snack / finished-meal indicators
_NON_COOKING_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\bravioli\b"),
    re.compile(r"chef\s+boyardee"),
    re.compile(r"clam\s+chowder"),
    re.compile(r"\bchunky\b"),
    re.compile(r"chili\s+mac"),
    re.compile(r"hot\s+dog\s+sauce"),
    re.compile(r"\bconey\b"),
    re.compile(r"macaroni\s*(?:&|and)\s*cheese"),
    re.compile(r"mac\s+and\s+cheese"),
    re.compile(r"\bramyun\b"),
    re.compile(r"\bramen\b"),
    re.compile(r"\bcrackers?\b"),
    re.compile(r"cheez[\s-]?it"),
    re.compile(r"\btriscuit\b"),
    re.compile(r"\bpita\b"),
    re.compile(r"\bjambalaya\b"),
    re.compile(r"\bcharcuterie\b"),
    re.compile(r"potato\s+chips?"),
    re.compile(r"tortilla\s+chips?"),
    re.compile(r"\bcookies?\b"),
    re.compile(r"\bcandy\b"),
    re.compile(r"\bcereal\b"),
    re.compile(r"\bapplesauce\b"),
    re.compile(r"\bsoda\b"),
    re.compile(r"progresso\b.*(?:onion|soup|chowder|minestrone|chicken\s+noodle)"),
    re.compile(r"\bspaghettios?\b"),
    re.compile(r"\bready\s+rice\b"),
)
_CONDENSED_COOKING_SOUP_RE = re.compile(
    r"cream\s+of\s+(?:mushroom|chicken|celery)|tomato\s+soup"
)
_COOKING_BEV_SNACK_OVERRIDE_RE = re.compile(
    r"\b(?:broth|stock|wine|vinegar|cocoa|chocolate\s+chip|baking|coconut\s+milk|water\s+chestnuts?)\b"
)
_VAGUE_PLACEHOLDERS: Set[str] = {
    "sauce",
    "creamy sauce",
    "reduced fat dressing",
    "dressing",
    "spices",
    "spice",
    "meat",
    "beans",
    "bean",
    "oil",
    "food",
    "mix",
    "condiment",
}

# Protected compound families: prevents base word <-> different compound false matches
_COMPOUND_GROUPS: Dict[str, Tuple[str, ...]] = {
    "butter": (
        "peanut butter",
        "almond butter",
        "cashew butter",
        "apple butter",
        "cocoa butter",
        "shea butter",
        "pumpkin butter",
    ),
    "cream": (
        "sour cream",
        "cream cheese",
        "creamed corn",
        "cream style",
        "ice cream",
        "coconut cream",
        "cream of mushroom",
        "cream of chicken",
        "cream of celery",
        "cream of tartar",
        "heavy cream",
        "whipping cream",
        "half and half",
    ),
    "milk": (
        "coconut milk",
        "buttermilk",
        "condensed milk",
        "evaporated milk",
        "almond milk",
        "oat milk",
        "soy milk",
    ),
    "pepper": (
        "bell pepper",
        "red pepper",
        "green pepper",
        "yellow pepper",
        "orange pepper",
        "jalapeno",
        "serrano",
        "poblano",
        "habanero",
        "cayenne",
        "chili pepper",
        "chile pepper",
        "pepperoni",
        "pepperoncini",
        "red pepper flake",
        "crushed red pepper",
        "sichuan pepper",
        "peppercorn",
        "black pepper",
        "white pepper",
    ),
    "onion": (
        "green onion",
        "spring onion",
        "onion powder",
        "french onion",
        "red onion",
        "pearl onion",
    ),
    "garlic": (
        "garlic powder",
        "garlic salt",
        "garlic paste",
        "black garlic",
    ),
    "tomato": (
        "tomato paste",
        "tomato sauce",
        "tomato puree",
        "marinara sauce",
        "pasta sauce",
        "sun dried tomato",
        "dried tomato",
        "canned tomato",
        "tomato soup",
        "tomato juice",
    ),
    "vinegar": (
        "balsamic vinegar",
        "rice vinegar",
        "apple cider vinegar",
        "cider vinegar",
        "red wine vinegar",
        "white wine vinegar",
        "sherry vinegar",
        "malt vinegar",
        "distilled vinegar",
        "white vinegar",
    ),
    "wine": (
        "red wine vinegar",
        "white wine vinegar",
        "rice wine vinegar",
        "red wine",
        "white wine",
        "cooking wine",
        "rice wine",
        "shaoxing wine",
        "sherry",
        "marsala",
    ),
    "stock": (
        "chicken stock",
        "chicken broth",
        "beef stock",
        "beef broth",
        "vegetable stock",
        "vegetable broth",
        "veggie broth",
        "bone broth",
        "mushroom stock",
        "fish stock",
        "seafood stock",
        "pork stock",
    ),
    "oil": (
        "olive oil",
        "sesame oil",
        "truffle oil",
        "chili oil",
        "coconut oil",
        "avocado oil",
        "peanut oil",
        "walnut oil",
        "grapeseed oil",
        "vegetable oil",
        "canola oil",
        "sunflower oil",
        "corn oil",
    ),
    "cheese": (
        "parmesan",
        "parmigiano",
        "feta",
        "ricotta",
        "mozzarella",
        "cheddar",
        "colby jack",
        "havarti",
        "muenster",
        "munster",
        "monterey jack",
        "pepper jack",
        "goat cheese",
        "gruyere",
        "blue cheese",
        "gorgonzola",
        "mascarpone",
        "brie",
        "camembert",
        "swiss",
        "provolone",
        "pecorino",
        "cotija",
        "queso",
        "halloumi",
        "burrata",
        "cream cheese",
        "cottage cheese",
        "american cheese",
        "asiago",
        "fontina",
        "manchego",
    ),
    "bean": (
        "green bean",
        "black bean",
        "kidney bean",
        "chili bean",
        "white bean",
        "cannellini",
        "pinto bean",
        "navy bean",
        "great northern",
        "garbanzo",
        "chickpea",
        "fava bean",
        "lima bean",
        "soybean",
        "edamame",
        "vanilla bean",
        "coffee bean",
        "cocoa bean",
    ),
    "corn": (
        "creamed corn",
        "cornstarch",
        "corn starch",
        "cornmeal",
        "corn meal",
        "corn tortilla",
        "corn syrup",
        "corn flour",
        "popcorn",
        "peppercorn",
        "acorn",
    ),
    "egg": (
        "egg noodle",
        "egg roll",
        "eggplant",
    ),
    "pasta": (
        "tomato paste",
        "pasta sauce",
        "cavatappi",
        "penne",
        "rigatoni",
        "spaghetti",
        "linguine",
        "fettuccine",
        "pappardelle",
        "bucatini",
        "fusilli",
        "farfalle",
        "orzo",
        "lasagna",
        "fideo",
        "spaetzle",
        "macaroni",
        "ramen",
        "udon",
        "soba",
        "egg noodle",
    ),
    "soy": (
        "sweet soy sauce",
        "soy sauce",
        "soy milk",
        "soybean",
    ),
}

_GENERIC_OIL_TERMS = {"oil", "vegetable oil", "canola oil", "neutral oil", "cooking oil", "high heat oil"}
_GENERIC_CHEESE_TERMS = {"cheese", "shredded cheese", "grated cheese", "melted cheese"}

# Single tokens too broad/ambiguous to justify a match on their own
_BROAD_UNSAFE_SINGLE_TOKENS: Set[str] = {
    "red",
    "white",
    "green",
    "black",
    "yellow",
    "brown",
    "orange",
    "golden",
    "dark",
    "light",
    "sweet",
    "hot",
    "mild",
    "spicy",
    "smoked",
    "roasted",
    "toasted",
    "style",
    "sauce",
    "mix",
    "meat",
    "soup",
    "broth",
    "stock",
    "base",
    "paste",
    "powder",
    "flake",
    "seed",
    "leaf",
    "root",
    "juice",
    "water",
    "cheese",
    "bean",
    "pepper",
    "oil",
    "butter",
    "cream",
    "milk",
    "vinegar",
    "wine",
    "rice",
    "pasta",
    "noodle",
    "bread",
    "flour",
    "sugar",
    "salt",
    "chicken",
    "beef",
    "pork",
    "turkey",
    "lamb",
    "fish",
    "corn",
    "tomato",
    "onion",
    "chili",
    "chile",
    "herb",
    "spice",
    "seasoning",
    "dressing",
    "french",
    "italian",
    "mexican",
    "asian",
    "german",
    "japanese",
    "english",
    "new",
    "good",
    "best",
    "old",
    "fat",
    "pure",
    "wild",
    "sea",
    "sour",
    "dry",
    "fruity",
    "heat",
    "high",
    "chip",
    "stick",
    "cube",
    "slice",
    "piece",
    "link",
    "patty",
    "can",
    "jar",
    "bag",
    "box",
    "cup",
    "tbsp",
    "tsp",
    "oz",
    "lb",
    "egg",
    "cake",
    "pie",
    "tart",
    "roll",
    "bun",
    "soup",
    "stew",
    "dip",
    "rub",
    "glaze",
    "marinade",
    "puree",
    "relish",
}

# Ultra-common staples excluded when choosing SQL candidate retrieval tokens for pantry-first search
_MICRO_SEARCH_TOKENS: Set[str] = {
    "salt",
    "pepper",
    "black pepper",
    "water",
    "oil",
    "olive oil",
    "vegetable oil",
    "butter",
    "sugar",
    "flour",
    "garlic",
    "onion",
    "egg",
} | _BROAD_UNSAFE_SINGLE_TOKENS

_MICRO_DEDUCT_STAPLES: Set[str] = {
    "salt",
    "kosher salt",
    "sea salt",
    "water",
    "black pepper",
    "pepper",
}


def _singularize_word(w: str) -> str:
    if w in _SINGULAR_MAP:
        return _SINGULAR_MAP[w]
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


@lru_cache(maxsize=8192)
def _normalize_phrase(raw: str) -> Tuple[str, Tuple[str, ...]]:
    """Return (space-joined singularized normalized phrase, token tuple)."""
    low = (raw or "").strip().lower()
    if not low:
        return "", ()
    # Strip parenthetical notes like "(about 4 ounces)"
    low = re.sub(r"\([^)]*\)", " ", low)
    low = low.replace("ñ", "n").replace("è", "e").replace("é", "e").replace("ê", "e")
    low = low.replace("sun-dried", "sun dried").replace("extra-virgin", "extra virgin")
    low = low.replace("all-purpose", "all purpose")
    words = _ALPHA_WORD_RE.findall(low)
    kept: List[str] = []
    for w in words:
        if w in _PREP_STOPWORDS or w.isdigit():
            continue
        sw = _singularize_word(w)
        if len(sw) >= 2 and sw not in _PREP_STOPWORDS:
            kept.append(sw)
    return " ".join(kept), tuple(kept)


_NORMALIZED_COMPOUND_GROUPS: Dict[str, Tuple[str, ...]] = {
    base: tuple(
        t_norm
        for term in terms
        if (t_norm := _normalize_phrase(term)[0])
    )
    for base, terms in _COMPOUND_GROUPS.items()
}


def _matched_compounds(phrase: str, base_word: str) -> Set[str]:
    hits: Set[str] = set()
    padded = f" {phrase} "
    for t_norm in _NORMALIZED_COMPOUND_GROUPS[base_word]:
        if f" {t_norm} " in padded:
            hits.add(t_norm)
    return hits


def _clean_brand_noise(raw: str) -> str:
    cleaned = _BRAND_NOISE_RE.sub(" ", raw or "")
    cleaned = re.sub(r"[,;:/|()\[\]{}\"'`~*]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -–—.,")
    return cleaned.lower()


def normalize_pantry_item(item_name: str, category: str = "") -> Tuple[str, bool]:
    """Normalize a raw/branded pantry item name into (canonical_ingredient, is_cooking_ingredient)."""
    raw = re.sub(r"\s+", " ", (item_name or "").strip())
    if not raw:
        return "", False
    low = raw.lower()
    cat = (category or "").strip()

    # Determine whether this is a cooking ingredient vs ready-to-eat snack/meal/vague label
    is_cooking = True
    if cat in {"Snacks & Sweets", "Beverages"} and not _COOKING_BEV_SNACK_OVERRIDE_RE.search(low):
        is_cooking = False
    elif any(pat.search(low) for pat in _NON_COOKING_PATTERNS):
        is_cooking = False
    elif re.search(r"\bsoup\b", low) and not _CONDENSED_COOKING_SOUP_RE.search(low):
        is_cooking = False
    elif low in _VAGUE_PLACEHOLDERS:
        is_cooking = False

    # Check explicit bilingual/branded canonical aliases first
    canonical = ""
    for pat, target in _CANONICAL_ALIASES:
        if pat.search(low):
            canonical = target
            break

    if not canonical:
        stripped = _clean_brand_noise(low)
        canonical = stripped if stripped else low

    # Re-check vague placeholder after brand stripping (e.g. "Kroger Sauce" -> "sauce")
    if canonical in _VAGUE_PLACEHOLDERS:
        is_cooking = False

    return canonical, is_cooking


def _word_boundary_in(needle: str, haystack: str) -> bool:
    if not needle or not haystack:
        return False
    return f" {needle} " in f" {haystack} "


@lru_cache(maxsize=8192)
def _phrase_meta(raw: str) -> Tuple[str, Tuple[str, ...], frozenset[str], Dict[str, frozenset[str]]]:
    """Cached metadata for any normalized ingredient/pantry phrase."""
    phrase, tok_list = _normalize_phrase(raw)
    tok_set = frozenset(tok_list)
    if not phrase:
        return "", (), tok_set, {}
    comp_map: Dict[str, frozenset[str]] = {}
    padded = f" {phrase} "
    for base, norm_terms in _NORMALIZED_COMPOUND_GROUPS.items():
        if base in tok_set or any(f" {t} " in padded for t in norm_terms):
            hits = frozenset(t for t in norm_terms if f" {t} " in padded)
            if hits:
                comp_map[base] = hits
    return phrase, tok_list, tok_set, comp_map


def _has_compound_conflict_fast(
    p_phrase: str,
    p_tokens: frozenset[str],
    p_comp: Dict[str, frozenset[str]],
    r_phrase: str,
    r_tokens: frozenset[str],
    r_comp: Dict[str, frozenset[str]],
) -> bool:
    """Reject false positives across protected compound ingredient families using precomputed metadata."""
    stock_words = ("stock", "broth", "bouillon")
    p_is_stock = any(w in p_tokens for w in stock_words)
    r_is_stock = any(w in r_tokens for w in stock_words)
    if p_is_stock != r_is_stock:
        return True
    if p_is_stock and r_is_stock:
        p_kinds = p_comp.get("stock")
        r_kinds = r_comp.get("stock")
        if p_kinds and r_kinds:
            p_base = {k.replace("broth", "stock").replace("veggie", "vegetable") for k in p_kinds}
            r_base = {k.replace("broth", "stock").replace("veggie", "vegetable") for k in r_kinds}
            if not (p_base & r_base):
                return True

    if ("noodle" in p_tokens) != ("noodle" in r_tokens) and ("egg" in p_tokens and "egg" in r_tokens):
        return True

    if ("paste" in p_tokens) != ("paste" in r_tokens) and ("pasta" in p_tokens or "pasta" in r_tokens):
        return True

    if "oil" in p_tokens or "oil" in r_tokens:
        p_oils = p_comp.get("oil")
        r_oils = r_comp.get("oil")
        p_norm_generic = p_phrase in _GENERIC_OIL_TERMS
        r_norm_generic = r_phrase in _GENERIC_OIL_TERMS
        if p_oils and r_oils and not (p_oils & r_oils):
            gen_set = {"vegetable oil", "canola oil", "neutral oil", "cooking oil"}
            if not ((p_oils & gen_set) and (r_oils & gen_set)):
                return True
        elif p_norm_generic and r_oils and not (r_oils & {"vegetable oil", "canola oil"}):
            return True
        elif r_norm_generic and p_oils and not (p_oils & {"vegetable oil", "canola oil"}):
            return True

    p_ch = p_comp.get("cheese")
    r_ch = r_comp.get("cheese")
    if "cheese" in p_tokens or "cheese" in r_tokens or p_ch or r_ch:
        if p_ch and r_ch and not (p_ch & r_ch):
            return True
        if (p_phrase in _GENERIC_CHEESE_TERMS) and r_ch:
            return True
        if (r_phrase in _GENERIC_CHEESE_TERMS) and p_ch:
            return True

    # Only inspect protected base groups present on both sides
    for base_word in _NORMALIZED_COMPOUND_GROUPS:
        if base_word in {"oil", "cheese", "stock", "egg", "pasta"}:
            continue
        p_cmps = p_comp.get(base_word)
        r_cmps = r_comp.get(base_word)
        p_has_base = base_word in p_tokens
        r_has_base = base_word in r_tokens
        if not (p_has_base or p_cmps) or not (r_has_base or r_cmps):
            continue
        if p_cmps and r_cmps:
            if not (p_cmps & r_cmps):
                return True
        elif p_cmps and not r_cmps and r_has_base:
            if base_word == "pepper" and "black pepper" in p_cmps and r_phrase == "pepper":
                continue
            return True
        elif r_cmps and not p_cmps and p_has_base:
            if base_word == "pepper" and "black pepper" in r_cmps and p_phrase == "pepper":
                continue
            return True

    if "wine" in p_tokens and "wine" in r_tokens:
        color_set = {"red", "white", "rice", "shaoxing"}
        p_colors = p_tokens & color_set
        r_colors = r_tokens & color_set
        if p_colors and r_colors and not (p_colors & r_colors):
            return True

    return False


def _single_branch_matches(p_raw: str, r_branch: str) -> bool:
    p_phrase, p_tok_list, p_tokens, p_comp = _phrase_meta(p_raw)
    r_phrase, r_tok_list, r_tokens, r_comp = _phrase_meta(r_branch)
    if not p_phrase or not r_phrase:
        return False

    if _has_compound_conflict_fast(p_phrase, p_tokens, p_comp, r_phrase, r_tokens, r_comp):
        return False

    # Treat broth and stock as synonymous once compound-conflict check has confirmed same protein/kind
    if "broth" in p_tokens or "broth" in r_tokens:
        p_tok_list = tuple("stock" if t == "broth" else t for t in p_tok_list)
        r_tok_list = tuple("stock" if t == "broth" else t for t in r_tok_list)
        p_phrase = " ".join(p_tok_list)
        r_phrase = " ".join(r_tok_list)
        p_tokens = frozenset(p_tok_list)
        r_tokens = frozenset(r_tok_list)

    # 1. Exact normalized equality
    if p_phrase == r_phrase:
        return True

    # 2. Whole-word boundary phrase containment
    if _word_boundary_in(p_phrase, r_phrase):
        if len(p_tok_list) >= 2:
            return True
        if p_tok_list[0] not in _BROAD_UNSAFE_SINGLE_TOKENS:
            return True
        if r_phrase == p_phrase:
            return True
        if p_phrase in {"butter", "salt", "sugar", "flour", "egg", "milk", "cream", "onion", "tomato", "corn", "rice", "bread", "wine", "vinegar", "cheese"}:
            return True
        return False

    if _word_boundary_in(r_phrase, p_phrase):
        if len(r_tok_list) >= 2:
            return True
        if r_tok_list[0] not in _BROAD_UNSAFE_SINGLE_TOKENS:
            return True
        if r_phrase in {"salt", "mustard", "butter", "sugar", "flour", "egg", "cheese", "garlic", "onion", "rice"}:
            return True
        return False

    # 3. Multi-word specific subset match (e.g. "colby jack cheese" in "shredded colby jack cheese")
    if len(p_tokens) >= 2 and p_tokens.issubset(r_tokens):
        return True

    # 4. Reverse specific multi-word subset ONLY if all recipe tokens are specific/present
    if len(r_tokens) >= 2 and r_tokens.issubset(p_tokens):
        return True

    # 5. Single specific non-broad ingredient token match
    if len(p_tokens) == 1:
        tok = p_tok_list[0]
        if tok not in _BROAD_UNSAFE_SINGLE_TOKENS and tok in r_tokens:
            return True

    return False


def _split_alternatives(recipe_item: str) -> List[str]:
    parts = re.split(r"\s+or\s+", (recipe_item or "").strip(), flags=re.IGNORECASE)
    cleaned = [p.strip() for p in parts if p.strip()]
    return cleaned if cleaned else [recipe_item.strip()]


def match_ingredient_against_pantry(
    recipe_item: str,
    *,
    user_terms: Sequence[str] = (),
    pantry_entries: Sequence[Dict[str, Any]] = (),
    staple_terms: Sequence[str] = (),
    use_pantry: bool = True,
    include_staples: bool = True,
) -> Tuple[str, Optional[Dict[str, Any]]]:
    """Classify a single recipe ingredient line against user chips, live pantry, and staples.

    Returns (status, matched_entry_or_none) where status is one of:
      "user" | "pantry" | "staple" | "missing"
    """
    branches = _split_alternatives(recipe_item)

    if user_terms:
        for branch in branches:
            for u in user_terms:
                if _single_branch_matches(u, branch):
                    return "user", {"item_name": u, "source": "user"}

    if use_pantry and pantry_entries:
        for branch in branches:
            for entry in pantry_entries:
                if not entry.get("is_cooking_ingredient", True):
                    continue
                cand = str(entry.get("canonical_ingredient") or "").strip() or str(entry.get("item_name") or "").strip()
                if cand and _single_branch_matches(cand, branch):
                    return "pantry", entry

    if include_staples and staple_terms:
        for branch in branches:
            for st in staple_terms:
                if _single_branch_matches(st, branch):
                    return "staple", {"item_name": st, "source": "staple"}

    return "missing", None


def extract_pantry_search_tokens(
    pantry_items: Sequence[Dict[str, Any]],
    *,
    max_tokens: int = 60,
) -> Tuple[Set[str], Set[str]]:
    """Return (priority_tokens, all_cooking_tokens) from live cooking pantry items.

    Excludes micro-staples and overly broad words so SQL candidate retrieval on 83k+
    recipes stays fast and surfaces dishes that use distinctive stocked ingredients.
    """
    priority_tokens: List[str] = []
    seen_priority: Set[str] = set()
    all_tokens: Set[str] = set()

    # Sort expiring/fridge items first so they always fit inside max_tokens
    def _rank(it: Dict[str, Any]) -> Tuple[int, int]:
        exp = str(it.get("expiry_status") or "none")
        exp_rank = 0 if exp in ("expired", "soon") else 1
        loc = str(it.get("location") or "").lower()
        loc_rank = 0 if loc == "fridge" else (1 if loc == "freezer" else 2)
        return (exp_rank, loc_rank)

    for it in sorted(pantry_items, key=_rank):
        if not it.get("is_cooking_ingredient", True):
            continue
        raw = str(it.get("canonical_ingredient") or "").strip() or str(it.get("item_name") or "").strip()
        phrase, tok_list = _normalize_phrase(raw)
        if not phrase:
            continue
        all_tokens.add(phrase)
        for t in tok_list:
            if len(t) >= 3:
                all_tokens.add(t)

        # Prefer full phrase and specific single tokens for SQL index hits
        if phrase not in _MICRO_SEARCH_TOKENS and len(phrase) >= 3:
            if phrase not in seen_priority:
                seen_priority.add(phrase)
                priority_tokens.append(phrase)
        for t in tok_list:
            if len(t) >= 3 and t not in _MICRO_SEARCH_TOKENS and t not in seen_priority:
                seen_priority.add(t)
                priority_tokens.append(t)

    return set(priority_tokens[:max_tokens]), all_tokens


def is_micro_deduct_staple(item_name: str) -> bool:
    norm, _ = _normalize_phrase(item_name)
    return norm in _MICRO_DEDUCT_STAPLES


def evaluate_recipe_pantry(
    chef_conn: sqlite3.Connection,
    recipe: Dict[str, Any],
    *,
    include_pantry: bool = True,
    include_staples: bool = True,
) -> Dict[str, Any]:
    """Evaluate every ingredient line in a recipe against live pantry items and staples."""
    from .db import DEFAULT_PANTRY_STAPLES, get_chef_settings, list_pantry_items

    pantry_entries: List[Dict[str, Any]] = []
    if include_pantry:
        try:
            raw_items = list_pantry_items(chef_conn)
            pantry_entries = [it for it in raw_items if it.get("is_cooking_ingredient", True)]
        except Exception:
            pantry_entries = []

    staple_terms: List[str] = []
    if include_staples:
        try:
            settings = get_chef_settings(chef_conn)
            staple_terms = [
                str(x).strip().lower()
                for x in (settings.get("pantry_staples") or DEFAULT_PANTRY_STAPLES)
                if str(x).strip()
            ]
        except Exception:
            staple_terms = list(DEFAULT_PANTRY_STAPLES)

    ingredients_out: List[Dict[str, Any]] = []
    pantry_matched: List[str] = []
    staple_matched: List[str] = []
    expiring_matched: List[str] = []
    missing_ingredients: List[str] = []
    have_required = 0
    total_required = 0

    for ing in recipe.get("ingredients") or []:
        if not isinstance(ing, dict):
            continue
        item_text = str(ing.get("item") or "").strip()
        if not item_text:
            continue
        is_opt = bool(ing.get("optional", False))
        status, matched = match_ingredient_against_pantry(
            item_text,
            pantry_entries=pantry_entries,
            staple_terms=staple_terms,
            use_pantry=include_pantry,
            include_staples=include_staples,
        )
        matched_id = int(matched["id"]) if matched and matched.get("id") is not None else None
        matched_name = str(matched.get("item_name") or "") if matched else ""
        matched_loc = str(matched.get("location") or "") if matched else ""
        matched_canonical = str(matched.get("canonical_ingredient") or "") if matched else ""
        exp_status = str(matched.get("expiry_status") or "none") if matched else "none"

        if not is_opt:
            total_required += 1
            if status in ("pantry", "staple"):
                have_required += 1
            else:
                missing_ingredients.append(item_text)

        if status == "pantry":
            pantry_matched.append(item_text)
            if exp_status in ("soon", "expired") and matched_name not in expiring_matched:
                expiring_matched.append(matched_name)
        elif status == "staple":
            staple_matched.append(item_text)

        ingredients_out.append(
            {
                "item": item_text,
                "optional": is_opt,
                "status": status,
                "matched_pantry_id": matched_id,
                "matched_item_name": matched_name,
                "matched_canonical": matched_canonical,
                "matched_location": matched_loc,
                "expiry_status": exp_status,
            }
        )

    missing_count = max(0, total_required - have_required)
    match_pct = round((have_required / total_required) * 100) if total_required > 0 else 0
    return {
        "recipe_id": int(recipe.get("id") or 0),
        "total_required": total_required,
        "have_count": have_required,
        "missing_count": missing_count,
        "match_pct": min(100, match_pct),
        "pantry_matched": pantry_matched,
        "staple_matched": staple_matched,
        "expiring_matched": expiring_matched,
        "missing_ingredients": missing_ingredients,
        "ingredients": ingredients_out,
    }
