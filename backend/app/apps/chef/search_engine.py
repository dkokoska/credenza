from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
import json
import random
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from .db import (
    DEFAULT_PANTRY_STAPLES,
    _row_to_recipe,
    get_chef_settings,
    get_recipe,
    list_recipes,
)
from .nutrition_engine import EDITORIAL_DOMAINS, PERSONAL_SOURCE_TYPES

_ING_STOPWORDS: set[str] = {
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
    "extra-virgin",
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
}

_ALPHA_WORD_RE = re.compile(r"[a-z0-9]+")
_PROTEIN_LABELS: Tuple[str, ...] = (
    "chicken",
    "beef",
    "steak",
    "pork",
    "salmon",
    "shrimp",
    "cod",
    "fish",
    "lamb",
    "duck",
    "turkey",
    "tofu",
    "venison",
)

_NON_ENTREE_TITLE_RE = re.compile(
    r"\b("
    r"dressing|vinaigrette|marinade|spice rub|rub|seasoning|spice mix|"
    r"dip|frosting|icing|syrup|glaze|compote|jam|jelly|brine|"
    r"pickle|pickled|dough|pie crust|cocktail|smoothie|lemonade|punch|"
    r"sauce|gravy|salsa|pesto|chutney|aioli|mayonnaise|mayo|relish|"
    r"broth|stock|croutons|compound butter|dipping oil"
    r")\b"
)
_COMPOUND_BUTTER_END_RE = re.compile(r"\b(herb|garlic|honey|cinnamon|maple|lemon)\s+butter$")
_ENTREE_OVERRIDE_RE = re.compile(
    r"\b("
    r"chicken|beef|pork|steak|salmon|shrimp|cod|tilapia|fish|tuna|turkey|lamb|"
    r"sausage|meatball|meatballs|meatloaf|burger|burgers|sandwich|panini|wrap|"
    r"pasta|spaghetti|penne|rigatoni|linguine|fettuccine|noodle|noodles|"
    r"lasagna|ravioli|gnocchi|mac|taco|tacos|enchilada|enchiladas|burrito|"
    r"fajita|fajitas|quesadilla|bowl|bowls|skillet|casserole|bake|stew|chili|"
    r"soup|curry|stir fry|stir-fry|roast|braise|risotto|pizza|flatbread|"
    r"kabob|kebab|pot pie|frittata|quiche|bibimbap|ramen|pho|pad thai|"
    r"teriyaki|piccata|marsala|parmesan|alfredo|bolognese|stroganoff|scampi|"
    r"shawarma|gyro"
    r")\b"
)
_SIMILAR_MICRO_TOKENS: set[str] = {
    "salt", "pepper", "black", "kosher", "water", "oil", "olive",
    "vegetable", "canola", "butter", "sugar", "flour", "garlic",
    "onion", "egg", "milk", "cream",
}
_SIMILAR_TITLE_STOPWORDS: set[str] = {
    "easy", "best", "quick", "simple", "classic", "homemade", "recipe",
    "ultimate", "perfect", "delicious", "dinner", "weeknight", "with",
    "and", "the", "for", "style", "baked", "roasted", "grilled", "pan",
    "slow", "cooker", "instant", "pot", "one", "creamy", "spicy", "crispy",
}
_CORE_STAPLE_PRIORITY_TOKENS: Tuple[str, ...] = (
    "chicken", "beef", "egg", "pasta", "rice", "cheese", "tomato",
    "cream", "pork", "salmon", "shrimp", "potato",
)


def _is_dinner_entree_recipe(
    rec: Dict[str, Any],
    *,
    enforce_min_ingredients: bool = True,
) -> bool:
    """Return True if a recipe looks like a real dinner entree rather than a dressing/sauce/condiment."""
    cat = str(rec.get("category") or "").strip()
    if cat in {"Sauce", "Dessert", "Breakfast"}:
        return False
    req_ings = [i for i in (rec.get("ingredients") or []) if not i.get("optional")]
    if enforce_min_ingredients and len(req_ings) < 4:
        return False
    title_low = (rec.get("title") or "").strip().lower()
    if not title_low:
        return False
    if _COMPOUND_BUTTER_END_RE.search(title_low) and not _ENTREE_OVERRIDE_RE.search(title_low):
        return False
    if _NON_ENTREE_TITLE_RE.search(title_low) and not _ENTREE_OVERRIDE_RE.search(title_low):
        return False
    return True


def _singularize_word(w: str) -> str:
    if w in _SINGULAR_MAP:
        return _SINGULAR_MAP[w]
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


def canonicalize_ingredient_tokens(item_name: str) -> List[str]:
    """Extract normalized canonical phrase + single tokens for inverted ingredient indexing."""
    low = (item_name or "").strip().lower()
    if not low:
        return []
    raw_words = _ALPHA_WORD_RE.findall(low)
    kept: List[str] = []
    for w in raw_words:
        if w in _ING_STOPWORDS or w.isdigit():
            continue
        sw = _singularize_word(w)
        if len(sw) >= 3 and sw not in _ING_STOPWORDS:
            kept.append(sw)
    if not kept:
        return []
    tokens: List[str] = []
    seen: set[str] = set()
    if len(kept) > 1:
        phrase = " ".join(kept)
        seen.add(phrase)
        tokens.append(phrase)
    for w in kept:
        if w not in seen:
            seen.add(w)
            tokens.append(w)
    return tokens


def _extract_index_rows_from_record(
    recipe_id: int,
    title: str,
    subtitle: str,
    cuisine: str,
    category: str,
    source_domain: str,
    tags_json: str,
    ingredients_json: str,
) -> Tuple[Tuple[Any, ...], List[Tuple[int, str]]]:
    try:
        tags = json.loads(tags_json or "[]")
    except Exception:
        tags = []
    try:
        ings = json.loads(ingredients_json or "[]")
    except Exception:
        ings = []

    ing_names: List[str] = []
    token_set: set[str] = set()
    for ing in ings:
        if isinstance(ing, dict):
            nm = str(ing.get("item") or "").strip()
        elif isinstance(ing, str):
            nm = ing.strip()
        else:
            nm = ""
        if not nm:
            continue
        ing_names.append(nm)
        for tok in canonicalize_ingredient_tokens(nm):
            token_set.add(tok)

    fts_row = (
        recipe_id,
        title or "",
        subtitle or "",
        cuisine or "",
        category or "",
        source_domain or "",
        " ".join(str(t) for t in tags if str(t).strip()),
        " | ".join(ing_names),
    )
    ri_rows = [(recipe_id, tok) for tok in token_set]
    return fts_row, ri_rows


def index_single_recipe(conn: sqlite3.Connection, recipe_id: int) -> None:
    row = conn.execute(
        """
        SELECT id, title, subtitle, cuisine, category, source_domain, tags_json, ingredients_json
        FROM chef_recipes WHERE id = ?
        """,
        (recipe_id,),
    ).fetchone()
    conn.execute("DELETE FROM chef_recipes_fts WHERE recipe_id = ?", (recipe_id,))
    conn.execute("DELETE FROM chef_recipe_ingredients WHERE recipe_id = ?", (recipe_id,))
    if row is None:
        conn.commit()
        return
    fts_row, ri_rows = _extract_index_rows_from_record(
        int(row["id"]),
        str(row["title"] or ""),
        str(row["subtitle"] or ""),
        str(row["cuisine"] or ""),
        str(row["category"] or ""),
        str(row["source_domain"] or ""),
        str(row["tags_json"] or "[]"),
        str(row["ingredients_json"] or "[]"),
    )
    conn.execute(
        """
        INSERT INTO chef_recipes_fts
            (recipe_id, title, subtitle, cuisine, category, source_domain, tags_text, ingredients_text)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        fts_row,
    )
    if ri_rows:
        conn.executemany(
            "INSERT INTO chef_recipe_ingredients (recipe_id, token) VALUES (?, ?)",
            ri_rows,
        )
    conn.commit()


def remove_recipe_from_index(conn: sqlite3.Connection, recipe_id: int) -> None:
    conn.execute("DELETE FROM chef_recipes_fts WHERE recipe_id = ?", (recipe_id,))
    conn.execute("DELETE FROM chef_recipe_ingredients WHERE recipe_id = ?", (recipe_id,))
    conn.commit()


def index_recipe_ids(conn: sqlite3.Connection, recipe_ids: List[int]) -> int:
    if not recipe_ids:
        return 0
    fts_batch: List[Tuple[Any, ...]] = []
    ri_batch: List[Tuple[int, str]] = []
    indexed = 0
    for idx in range(0, len(recipe_ids), 500):
        chunk = [int(x) for x in recipe_ids[idx : idx + 500]]
        ph = ",".join("?" for _ in chunk)
        conn.execute(f"DELETE FROM chef_recipes_fts WHERE recipe_id IN ({ph})", chunk)
        conn.execute(f"DELETE FROM chef_recipe_ingredients WHERE recipe_id IN ({ph})", chunk)
        rows = conn.execute(
            f"""
            SELECT id, title, subtitle, cuisine, category, source_domain, tags_json, ingredients_json
            FROM chef_recipes WHERE id IN ({ph})
            """,
            chunk,
        ).fetchall()
        for row in rows:
            fts_row, ri_rows = _extract_index_rows_from_record(
                int(row["id"]),
                str(row["title"] or ""),
                str(row["subtitle"] or ""),
                str(row["cuisine"] or ""),
                str(row["category"] or ""),
                str(row["source_domain"] or ""),
                str(row["tags_json"] or "[]"),
                str(row["ingredients_json"] or "[]"),
            )
            fts_batch.append(fts_row)
            ri_batch.extend(ri_rows)
            indexed += 1
    if fts_batch:
        conn.executemany(
            """
            INSERT INTO chef_recipes_fts
                (recipe_id, title, subtitle, cuisine, category, source_domain, tags_text, ingredients_text)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            fts_batch,
        )
    if ri_batch:
        conn.executemany(
            "INSERT INTO chef_recipe_ingredients (recipe_id, token) VALUES (?, ?)",
            ri_batch,
        )
    conn.commit()
    return indexed


def rebuild_search_indexes(conn: sqlite3.Connection) -> int:
    conn.execute("DELETE FROM chef_recipes_fts")
    conn.execute("DELETE FROM chef_recipe_ingredients")
    conn.commit()

    last_id = 0
    total = 0
    chunk_size = 4000
    while True:
        rows = conn.execute(
            """
            SELECT id, title, subtitle, cuisine, category, source_domain, tags_json, ingredients_json
            FROM chef_recipes
            WHERE id > ?
            ORDER BY id ASC
            LIMIT ?
            """,
            (last_id, chunk_size),
        ).fetchall()
        if not rows:
            break
        fts_batch: List[Tuple[Any, ...]] = []
        ri_batch: List[Tuple[int, str]] = []
        for row in rows:
            last_id = int(row["id"])
            fts_row, ri_rows = _extract_index_rows_from_record(
                last_id,
                str(row["title"] or ""),
                str(row["subtitle"] or ""),
                str(row["cuisine"] or ""),
                str(row["category"] or ""),
                str(row["source_domain"] or ""),
                str(row["tags_json"] or "[]"),
                str(row["ingredients_json"] or "[]"),
            )
            fts_batch.append(fts_row)
            ri_batch.extend(ri_rows)
            total += 1
        conn.executemany(
            """
            INSERT INTO chef_recipes_fts
                (recipe_id, title, subtitle, cuisine, category, source_domain, tags_text, ingredients_text)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            fts_batch,
        )
        if ri_batch:
            conn.executemany(
                "INSERT INTO chef_recipe_ingredients (recipe_id, token) VALUES (?, ?)",
                ri_batch,
            )
        conn.commit()
    return total


def rebuild_fts_index_only(conn: sqlite3.Connection) -> int:
    """Clear and repopulate chef_recipes_fts in chunks without touching chef_recipe_ingredients."""
    conn.execute("DELETE FROM chef_recipes_fts")
    conn.commit()

    last_id = 0
    total = 0
    chunk_size = 4000
    while True:
        rows = conn.execute(
            """
            SELECT id, title, subtitle, cuisine, category, source_domain, tags_json, ingredients_json
            FROM chef_recipes
            WHERE id > ?
            ORDER BY id ASC
            LIMIT ?
            """,
            (last_id, chunk_size),
        ).fetchall()
        if not rows:
            break
        fts_batch: List[Tuple[Any, ...]] = []
        for row in rows:
            last_id = int(row["id"])
            fts_row, _ = _extract_index_rows_from_record(
                last_id,
                str(row["title"] or ""),
                str(row["subtitle"] or ""),
                str(row["cuisine"] or ""),
                str(row["category"] or ""),
                str(row["source_domain"] or ""),
                str(row["tags_json"] or "[]"),
                str(row["ingredients_json"] or "[]"),
            )
            fts_batch.append(fts_row)
            total += 1
        conn.executemany(
            """
            INSERT INTO chef_recipes_fts
                (recipe_id, title, subtitle, cuisine, category, source_domain, tags_text, ingredients_text)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            fts_batch,
        )
        conn.commit()
    return total


def ensure_index_ready(conn: sqlite3.Connection) -> bool:
    fts_cnt = int(conn.execute("SELECT COUNT(*) FROM chef_recipes_fts").fetchone()[0])
    if fts_cnt > 0:
        return True
    rec_cnt = int(conn.execute("SELECT COUNT(*) FROM chef_recipes").fetchone()[0])
    if 0 < rec_cnt <= 5000:
        rebuild_search_indexes(conn)
        return True
    return False


def _safe_fts_query(q: str) -> str:
    tokens = re.findall(r"[A-Za-z0-9]+", q or "")
    if not tokens:
        return ""
    return " ".join(f'"{t}"*' for t in tokens[:8])


def _append_common_filters(
    where: List[str],
    params: List[Any],
    *,
    alias: str = "r",
    scope: str = "all",
    collection_id: Optional[int] = None,
    category: str = "",
    cuisine: str = "",
    source_domain: str = "",
    quality_tier: str = "all",
    favorite_only: bool = False,
    max_minutes: Optional[int] = None,
    max_calories: Optional[int] = None,
    min_protein: Optional[int] = None,
    tag: str = "",
) -> None:
    sc = (scope or "all").strip().lower()
    if sc == "cookbook":
        p_ph = ",".join("?" for _ in PERSONAL_SOURCE_TYPES)
        where.append(
            f"({alias}.favorite = 1 OR {alias}.cook_count > 0 OR {alias}.source_type IN ({p_ph}) "
            f"OR {alias}.id IN (SELECT recipe_id FROM chef_collection_items))"
        )
        params.extend(sorted(PERSONAL_SOURCE_TYPES))
    elif sc == "library":
        where.append(f"{alias}.source_type IN ('github', 'kaggle', 'dataset')")

    if collection_id is not None:
        where.append(
            f"{alias}.id IN (SELECT recipe_id FROM chef_collection_items WHERE collection_id = ?)"
        )
        params.append(int(collection_id))

    qt = (quality_tier or "all").strip().lower()
    if qt == "editorial":
        ed_ph = ",".join("?" for _ in EDITORIAL_DOMAINS)
        where.append(f"LOWER({alias}.source_domain) IN ({ed_ph})")
        params.extend(sorted(EDITORIAL_DOMAINS))
    elif qt == "personal":
        p_ph = ",".join("?" for _ in PERSONAL_SOURCE_TYPES)
        where.append(f"{alias}.source_type IN ({p_ph})")
        params.extend(sorted(PERSONAL_SOURCE_TYPES))

    catl = (category or "").strip().lower()
    if catl and catl != "all":
        where.append(f"LOWER({alias}.category) = ?")
        params.append(catl)

    cul = (cuisine or "").strip().lower()
    if cul and cul != "all":
        where.append(f"LOWER({alias}.cuisine) = ?")
        params.append(cul)

    doml = (source_domain or "").strip().lower()
    if doml and doml != "all":
        where.append(f"LOWER({alias}.source_domain) = ?")
        params.append(doml)

    if favorite_only:
        where.append(f"{alias}.favorite = 1")

    if max_minutes is not None:
        where.append(f"({alias}.prep_minutes + {alias}.cook_minutes) <= ?")
        params.append(int(max_minutes))

    if max_calories is not None:
        where.append(f"{alias}.calories IS NOT NULL AND {alias}.calories <= ?")
        params.append(int(max_calories))

    if min_protein is not None:
        where.append(f"{alias}.protein_g IS NOT NULL AND {alias}.protein_g >= ?")
        params.append(int(min_protein))

    tagl = (tag or "").strip().lower()
    if tagl:
        esc = tagl.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where.append(f"LOWER({alias}.tags_json) LIKE ? ESCAPE '\\'")
        params.append(f"%{esc}%")


def search_recipes_indexed(
    conn: sqlite3.Connection,
    *,
    q: str = "",
    scope: str = "all",
    collection_id: Optional[int] = None,
    category: str = "",
    cuisine: str = "",
    source_domain: str = "",
    quality_tier: str = "all",
    favorite_only: bool = False,
    max_minutes: Optional[int] = None,
    max_calories: Optional[int] = None,
    min_protein: Optional[int] = None,
    tag: str = "",
    limit: int = 60,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    safe_limit = max(1, min(5000, int(limit)))
    safe_offset = max(0, int(offset))
    q_clean = (q or "").strip()
    fts_q = _safe_fts_query(q_clean)

    where: List[str] = []
    params: List[Any] = []
    _append_common_filters(
        where,
        params,
        alias="r",
        scope=scope,
        collection_id=collection_id,
        category=category,
        cuisine=cuisine,
        source_domain=source_domain,
        quality_tier=quality_tier,
        favorite_only=favorite_only,
        max_minutes=max_minutes,
        max_calories=max_calories,
        min_protein=min_protein,
        tag=tag,
    )

    if q_clean and fts_q and ensure_index_ready(conn):
        where_sql = f"chef_recipes_fts MATCH ?" + (" AND " + " AND ".join(where) if where else "")
        sql = (
            "SELECT r.* FROM chef_recipes_fts "
            "JOIN chef_recipes r ON r.id = chef_recipes_fts.recipe_id "
            f"WHERE {where_sql} "
            "ORDER BY r.favorite DESC, bm25(chef_recipes_fts) ASC "
            "LIMIT ? OFFSET ?"
        )
        rows = conn.execute(sql, [fts_q, *params, safe_limit, safe_offset]).fetchall()
        return [_row_to_recipe(row) for row in rows]

    if q_clean:
        ql = q_clean.lower()
        esc = ql.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pat = f"%{esc}%"
        where.append(
            "(LOWER(r.title) LIKE ? ESCAPE '\\' OR LOWER(r.subtitle) LIKE ? ESCAPE '\\' "
            "OR LOWER(r.cuisine) LIKE ? ESCAPE '\\' OR LOWER(r.source_domain) LIKE ? ESCAPE '\\' "
            "OR LOWER(r.tags_json) LIKE ? ESCAPE '\\' OR LOWER(r.ingredients_json) LIKE ? ESCAPE '\\')"
        )
        params.extend([pat, pat, pat, pat, pat, pat])

    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    sql = (
        "SELECT r.* FROM chef_recipes r"
        f"{where_sql} "
        "ORDER BY r.favorite DESC, r.updated_at DESC, r.id DESC "
        "LIMIT ? OFFSET ?"
    )
    rows = conn.execute(sql, [*params, safe_limit, safe_offset]).fetchall()
    return [_row_to_recipe(row) for row in rows]


def _score_ingredient_line(
    item_lower: str,
    user_phrases: List[str],
    user_tokens: set[str],
    pantry_phrases: List[str],
    pantry_tokens: set[str],
    use_pantry: bool,
) -> str:
    from .pantry_matching import match_ingredient_against_pantry

    status, _ = match_ingredient_against_pantry(
        item_lower,
        user_terms=user_phrases,
        pantry_entries=[{"item_name": p, "canonical_ingredient": p, "is_cooking_ingredient": True} for p in pantry_phrases],
        staple_terms=(),
        use_pantry=use_pantry,
        include_staples=False,
    )
    return status


def _diversify_recipe_list(recipes: List[Dict[str, Any]], *, limit: int) -> List[Dict[str, Any]]:
    """Select recipes spread across distinct starting title words and cuisines so results feel varied."""
    picked: List[Dict[str, Any]] = []
    used_ids: set[int] = set()
    used_first_words: set[str] = set()
    cuisine_counts: Counter[str] = Counter()

    # Pass 1: unique starting word and <=2 per cuisine
    for rec in recipes:
        if len(picked) >= limit:
            break
        rid = int(rec["id"])
        if rid in used_ids:
            continue
        words = _ALPHA_WORD_RE.findall((rec.get("title") or "").lower())
        first_w = words[0] if words else str(rid)
        c_key = (rec.get("cuisine") or "").strip().lower()
        if first_w in used_first_words:
            continue
        if c_key and cuisine_counts[c_key] >= 2:
            continue
        used_ids.add(rid)
        used_first_words.add(first_w)
        if c_key:
            cuisine_counts[c_key] += 1
        picked.append(rec)

    # Pass 2: relax cuisine limit, keep unique starting word
    if len(picked) < limit:
        for rec in recipes:
            if len(picked) >= limit:
                break
            rid = int(rec["id"])
            if rid in used_ids:
                continue
            words = _ALPHA_WORD_RE.findall((rec.get("title") or "").lower())
            first_w = words[0] if words else str(rid)
            if first_w in used_first_words:
                continue
            used_ids.add(rid)
            used_first_words.add(first_w)
            picked.append(rec)

    # Pass 3: fill any remainder if corpus is tiny
    if len(picked) < limit:
        for rec in recipes:
            if len(picked) >= limit:
                break
            rid = int(rec["id"])
            if rid not in used_ids:
                used_ids.add(rid)
                picked.append(rec)

    return picked


def _diversify_match_list(matches: List[Dict[str, Any]], *, limit: int) -> List[Dict[str, Any]]:
    """Select ranked match wrappers spread across distinct starting title words and cuisines."""
    picked: List[Dict[str, Any]] = []
    used_ids: set[int] = set()
    used_first_words: set[str] = set()
    cuisine_counts: Counter[str] = Counter()

    for m in matches:
        if len(picked) >= limit:
            break
        rec = m["recipe"]
        rid = int(rec["id"])
        if rid in used_ids:
            continue
        words = _ALPHA_WORD_RE.findall((rec.get("title") or "").lower())
        first_w = words[0] if words else str(rid)
        c_key = (rec.get("cuisine") or "").strip().lower()
        if first_w in used_first_words:
            continue
        if c_key and cuisine_counts[c_key] >= 2:
            continue
        used_ids.add(rid)
        used_first_words.add(first_w)
        if c_key:
            cuisine_counts[c_key] += 1
        picked.append(m)

    if len(picked) < limit:
        for m in matches:
            if len(picked) >= limit:
                break
            rec = m["recipe"]
            rid = int(rec["id"])
            if rid in used_ids:
                continue
            words = _ALPHA_WORD_RE.findall((rec.get("title") or "").lower())
            first_w = words[0] if words else str(rid)
            if first_w in used_first_words:
                continue
            used_ids.add(rid)
            used_first_words.add(first_w)
            picked.append(m)

    if len(picked) < limit:
        for m in matches:
            if len(picked) >= limit:
                break
            rid = int(m["recipe"]["id"])
            if rid not in used_ids:
                used_ids.add(rid)
                picked.append(m)

    return picked


def match_vault_recipes_indexed(
    chef_conn: sqlite3.Connection,
    *,
    ingredients: List[str],
    mood: str = "",
    max_minutes: Optional[int] = None,
    max_calories: Optional[int] = None,
    min_protein: Optional[int] = None,
    cuisine: str = "",
    scope: str = "all",
    favorite_only: bool = False,
    use_pantry: bool = True,
    include_staples: bool = True,
    pantry_first: bool = False,
    max_missing: Optional[int] = None,
    prioritize_expiring: bool = False,
    dinners_only: bool = True,
    shuffle: bool = False,
    limit: int = 12,
) -> Dict[str, Any]:
    from .db import list_pantry_items
    from .pantry_matching import extract_pantry_search_tokens, match_ingredient_against_pantry

    total_in_db = int(chef_conn.execute("SELECT COUNT(*) FROM chef_recipes").fetchone()[0])
    settings = get_chef_settings(chef_conn)
    staple_terms = [
        str(p).strip().lower()
        for p in (settings.get("pantry_staples") or DEFAULT_PANTRY_STAPLES)
        if str(p).strip()
    ]
    clean_ings = [str(x).strip().lower() for x in ingredients if str(x).strip()]
    enforce_dinner = bool(dinners_only and scope != "cookbook" and not favorite_only)

    user_tokens: set[str] = set()
    for ing in clean_ings:
        user_tokens.update(canonicalize_ingredient_tokens(ing))

    pantry_entries: List[Dict[str, Any]] = []
    if use_pantry:
        try:
            raw_pantry = list_pantry_items(chef_conn)
            pantry_entries = [it for it in raw_pantry if it.get("is_cooking_ingredient", True)]
        except Exception:
            pantry_entries = []

    ensure_index_ready(chef_conn)
    ri_cnt = int(chef_conn.execute("SELECT COUNT(*) FROM chef_recipe_ingredients").fetchone()[0])

    candidates: List[Dict[str, Any]] = []
    used_pantry_retrieval = False
    if clean_ings and user_tokens and ri_cnt > 0:
        where: List[str] = []
        params: List[Any] = []
        _append_common_filters(
            where,
            params,
            alias="r",
            scope=scope,
            cuisine=cuisine,
            favorite_only=favorite_only,
            max_minutes=max_minutes,
            max_calories=max_calories,
            min_protein=min_protein,
        )
        if enforce_dinner:
            where.append("r.category = 'Dinner'")
        tok_ph = ",".join("?" for _ in user_tokens)
        where_extra = (" AND " + " AND ".join(where)) if where else ""
        sql_limit = 550 if shuffle else 350
        sql = (
            "SELECT r.*, COUNT(DISTINCT ri.token) AS hit_cnt "
            "FROM chef_recipe_ingredients ri "
            "JOIN chef_recipes r ON r.id = ri.recipe_id "
            f"WHERE ri.token IN ({tok_ph}){where_extra} "
            "GROUP BY r.id "
            "ORDER BY hit_cnt DESC, r.favorite DESC, COALESCE(r.rating, 0) DESC, r.id DESC "
            f"LIMIT {sql_limit}"
        )
        rows = chef_conn.execute(sql, [*sorted(user_tokens), *params]).fetchall()
        candidates = [_row_to_recipe(r) for r in rows]
    elif not clean_ings and not mood.strip() and (pantry_first or use_pantry) and (pantry_entries or (include_staples and staple_terms)) and ri_cnt > 0:
        priority_toks_raw, _ = extract_pantry_search_tokens(pantry_entries, max_tokens=60) if pantry_entries else ([], set())
        priority_toks = set(priority_toks_raw)
        if include_staples and staple_terms:
            staple_toks_all: set[str] = set()
            for st_term in staple_terms:
                staple_toks_all.update(canonicalize_ingredient_tokens(st_term))
            added_core = 0
            for ct in _CORE_STAPLE_PRIORITY_TOKENS:
                if ct in staple_toks_all and ct not in priority_toks:
                    priority_toks.add(ct)
                    added_core += 1
                    if added_core >= 12:
                        break
        if priority_toks:
            used_pantry_retrieval = True
            where_p: List[str] = []
            params_p: List[Any] = []
            _append_common_filters(
                where_p,
                params_p,
                alias="r",
                scope=scope,
                cuisine=cuisine,
                favorite_only=favorite_only,
                max_minutes=max_minutes,
                max_calories=max_calories,
                min_protein=min_protein,
            )
            if enforce_dinner:
                where_p.append("r.category = 'Dinner'")
            ed_ph = ",".join("?" for _ in EDITORIAL_DOMAINS)
            tok_ph = ",".join("?" for _ in priority_toks)
            where_extra = (" AND " + " AND ".join(where_p)) if where_p else ""
            sql_limit = 650 if shuffle else 450
            order_tail = "RANDOM()" if shuffle else "COALESCE(r.rating, 0) DESC"
            sql = (
                "SELECT r.*, COUNT(DISTINCT ri.token) AS hit_cnt "
                "FROM chef_recipe_ingredients ri "
                "JOIN chef_recipes r ON r.id = ri.recipe_id "
                f"WHERE ri.token IN ({tok_ph}){where_extra} "
                "GROUP BY r.id "
                "ORDER BY hit_cnt DESC, r.favorite DESC, "
                "CASE WHEN LENGTH(r.image_url) > 0 AND LOWER(r.image_url) NOT LIKE '%og-default%' THEN 0 ELSE 1 END, "
                f"CASE WHEN LOWER(r.source_domain) IN ({ed_ph}) THEN 0 ELSE 1 END, "
                f"{order_tail} "
                f"LIMIT {sql_limit}"
            )
            rows = chef_conn.execute(
                sql,
                [*sorted(priority_toks), *params_p, *sorted(EDITORIAL_DOMAINS)],
            ).fetchall()
            candidates = [_row_to_recipe(r) for r in rows]
    elif not clean_ings and not mood.strip():
        where_f: List[str] = []
        params_f: List[Any] = []
        _append_common_filters(
            where_f,
            params_f,
            alias="r",
            scope=scope,
            cuisine=cuisine,
            favorite_only=favorite_only,
            max_minutes=max_minutes,
            max_calories=max_calories,
            min_protein=min_protein,
        )
        pool: List[Dict[str, Any]] = []
        p_ph = ",".join("?" for _ in PERSONAL_SOURCE_TYPES)
        fav_where = list(where_f)
        fav_params = list(params_f)
        if not favorite_only:
            fav_where.append(f"(r.favorite = 1 OR r.source_type IN ({p_ph}))")
            fav_params.extend(sorted(PERSONAL_SOURCE_TYPES))
        fav_sql = (
            "SELECT r.* FROM chef_recipes r"
            + (" WHERE " + " AND ".join(fav_where) if fav_where else "")
            + " ORDER BY r.favorite DESC, r.updated_at DESC, r.id DESC LIMIT 6"
        )
        pool.extend(_row_to_recipe(r) for r in chef_conn.execute(fav_sql, fav_params).fetchall())

        ed_ph = ",".join("?" for _ in EDITORIAL_DOMAINS)
        div_where = list(where_f)
        div_params = list(params_f)
        if enforce_dinner:
            div_where.append("r.category = 'Dinner'")
        div_sql = (
            "SELECT r.* FROM chef_recipes r"
            + (" WHERE " + " AND ".join(div_where) if div_where else "")
            + f" ORDER BY CASE WHEN LENGTH(r.image_url) > 0 AND LOWER(r.image_url) NOT LIKE '%og-default%' THEN 0 ELSE 1 END, "
            f"CASE WHEN LOWER(r.source_domain) IN ({ed_ph}) THEN 0 ELSE 1 END, RANDOM() LIMIT 100"
        )
        div_rows = chef_conn.execute(div_sql, [*div_params, *sorted(EDITORIAL_DOMAINS)]).fetchall()
        pool.extend(_row_to_recipe(r) for r in div_rows)
        candidates = _diversify_recipe_list(pool, limit=max(12, int(limit) * 2))
    elif not clean_ings:
        candidates = search_recipes_indexed(
            chef_conn,
            q=mood.strip(),
            scope=scope,
            category="Dinner" if enforce_dinner else "",
            cuisine=cuisine,
            favorite_only=favorite_only,
            max_minutes=max_minutes,
            max_calories=max_calories,
            min_protein=min_protein,
            limit=300 if (max_missing is not None or shuffle) else 120,
        )
    else:
        candidates = list_recipes(chef_conn, limit=2500)

    # Fallback if pantry retrieval was empty (e.g. strict category/filters)
    if not candidates and not clean_ings and not mood.strip() and max_missing is None:
        where_f = []
        params_f = []
        _append_common_filters(
            where_f,
            params_f,
            alias="r",
            scope=scope,
            cuisine=cuisine,
            favorite_only=favorite_only,
            max_minutes=max_minutes,
            max_calories=max_calories,
            min_protein=min_protein,
        )
        if enforce_dinner:
            where_f.append("r.category = 'Dinner'")
        div_sql = (
            "SELECT r.* FROM chef_recipes r"
            + (" WHERE " + " AND ".join(where_f) if where_f else "")
            + " ORDER BY r.favorite DESC, RANDOM() LIMIT 80"
        )
        candidates = [_row_to_recipe(r) for r in chef_conn.execute(div_sql, params_f).fetchall()]

    mood_tokens = [w for w in _ALPHA_WORD_RE.findall((mood or "").lower()) if len(w) >= 3]
    vault_matches: List[Dict[str, Any]] = []

    for rec in candidates:
        if favorite_only and not rec["favorite"]:
            continue
        if enforce_dinner and not _is_dinner_entree_recipe(
            rec, enforce_min_ingredients=(total_in_db > 50)
        ):
            continue
        if max_minutes is not None and rec["total_minutes"] > int(max_minutes):
            continue
        if max_calories is not None and (rec["calories"] is None or rec["calories"] > int(max_calories)):
            continue
        if min_protein is not None and (rec["protein_g"] is None or rec["protein_g"] < int(min_protein)):
            continue
        if cuisine and cuisine.lower() != "all" and rec["cuisine"].lower() != cuisine.lower():
            continue

        rec_ings = [ing["item"] for ing in rec["ingredients"] if not ing.get("optional")]
        if not rec_ings:
            continue

        matched: List[str] = []
        pantry_matched: List[str] = []
        staple_matched: List[str] = []
        expiring_matched: List[str] = []
        missing: List[str] = []
        for r_item in rec_ings:
            kind, entry = match_ingredient_against_pantry(
                r_item,
                user_terms=clean_ings,
                pantry_entries=pantry_entries,
                staple_terms=staple_terms,
                use_pantry=use_pantry,
                include_staples=include_staples,
            )
            if kind == "user":
                matched.append(r_item)
            elif kind == "pantry":
                pantry_matched.append(r_item)
                if entry and str(entry.get("expiry_status") or "") in ("soon", "expired"):
                    exp_nm = str(entry.get("item_name") or r_item)
                    if exp_nm not in expiring_matched:
                        expiring_matched.append(exp_nm)
            elif kind == "staple":
                staple_matched.append(r_item)
            else:
                missing.append(r_item)

        if clean_ings and not matched:
            continue
        if max_missing is not None and len(missing) > int(max_missing):
            continue

        covered_cnt = len(matched) + len(pantry_matched) + len(staple_matched)
        total_req = max(1, covered_cnt + len(missing))
        pct = (
            round((covered_cnt / total_req) * 100)
            if (clean_ings or use_pantry or include_staples)
            else 0
        )
        blob = f"{rec['title']} {rec['cuisine']} {' '.join(rec['tags'])}".lower()
        mood_bonus = sum(1 for mt in mood_tokens if mt in blob)

        vault_matches.append(
            {
                "recipe": rec,
                "match_pct": min(100, pct),
                "matched_count": len(matched),
                "matched_ingredients": matched,
                "pantry_matched": pantry_matched,
                "staple_matched": staple_matched,
                "expiring_matched": expiring_matched,
                "missing_ingredients": missing[:8],
                "missing_count": len(missing),
                "_mood_bonus": mood_bonus,
            }
        )

    if used_pantry_retrieval or pantry_first:
        vault_matches.sort(
            key=lambda m: (
                len(m["expiring_matched"]) if prioritize_expiring else 0,
                m["matched_count"],
                -m["missing_count"],
                m["match_pct"],
                len(m["pantry_matched"]),
                m["_mood_bonus"],
                1 if m["recipe"].get("favorite") else 0,
                1 if (m["recipe"].get("image_url") and "og-default" not in str(m["recipe"].get("image_url")).lower()) else 0,
                1 if m["recipe"].get("source_domain") in EDITORIAL_DOMAINS else 0,
                m["recipe"].get("rating") or 0,
            ),
            reverse=True,
        )
    else:
        vault_matches.sort(
            key=lambda m: (
                len(m["expiring_matched"]) if prioritize_expiring else 0,
                m["matched_count"],
                m["match_pct"],
                -m["missing_count"],
                len(m["pantry_matched"]),
                m["_mood_bonus"],
                1 if m["recipe"].get("favorite") else 0,
                1 if (m["recipe"].get("image_url") and "og-default" not in str(m["recipe"].get("image_url")).lower()) else 0,
                1 if m["recipe"].get("source_domain") in EDITORIAL_DOMAINS else 0,
                m["recipe"].get("rating") or 0,
            ),
            reverse=True,
        )
    for m in vault_matches:
        m.pop("_mood_bonus", None)

    safe_limit = max(1, min(60, int(limit)))
    if shuffle and len(vault_matches) > safe_limit:
        pool_slice = vault_matches[: min(len(vault_matches), max(48, safe_limit * 4))]
        random.shuffle(pool_slice)
        final_matches = _diversify_match_list(pool_slice, limit=safe_limit)
    elif len(vault_matches) > safe_limit:
        final_matches = _diversify_match_list(vault_matches, limit=safe_limit)
    else:
        final_matches = vault_matches[:safe_limit]

    return {
        "matches": final_matches,
        "searched_count": total_in_db,
        "pantry_used": bool(use_pantry),
    }


def search_recipes_pantry_ready(
    conn: sqlite3.Connection,
    *,
    q: str = "",
    scope: str = "all",
    category: str = "",
    cuisine: str = "",
    favorite_only: bool = False,
    max_minutes: Optional[int] = None,
    max_calories: Optional[int] = None,
    min_protein: Optional[int] = None,
    max_missing: Optional[int] = 2,
    limit: int = 40,
) -> List[Dict[str, Any]]:
    res = match_vault_recipes_indexed(
        conn,
        ingredients=[],
        mood=q,
        max_minutes=max_minutes,
        max_calories=max_calories,
        min_protein=min_protein,
        cuisine=cuisine,
        scope=scope,
        favorite_only=favorite_only,
        use_pantry=True,
        include_staples=True,
        pantry_first=True,
        max_missing=max_missing if max_missing is not None else 2,
        limit=min(60, max(1, int(limit))),
    )
    catl = (category or "").strip().lower()
    out: List[Dict[str, Any]] = []
    for m in res["matches"]:
        rec = dict(m["recipe"])
        if catl and catl != "all" and str(rec.get("category") or "").lower() != catl:
            continue
        rec["pantry_match_pct"] = int(m["match_pct"])
        rec["pantry_missing_count"] = int(m["missing_count"])
        out.append(rec)
    return out


def _primary_protein_for_recipe(rec: Dict[str, Any]) -> str:
    blob = f"{rec['title']} {' '.join(i['item'] for i in rec['ingredients'][:8])}".lower()
    for prot in _PROTEIN_LABELS:
        if prot in blob:
            return prot
    return ""


def _perishable_items_for_recipe(rec: Dict[str, Any], pantry_tokens: set[str]) -> Dict[str, str]:
    perishables: Dict[str, str] = {}
    for ing in rec.get("ingredients") or []:
        if ing.get("optional"):
            continue
        aisle = str(ing.get("aisle") or "Other")
        if aisle not in {"Produce", "Meat & Seafood", "Dairy & Eggs"}:
            continue
        raw_name = str(ing.get("item") or "").strip()
        toks = canonicalize_ingredient_tokens(raw_name)
        if not toks:
            continue
        key = toks[-1]
        if key in pantry_tokens or key in {"salt", "pepper", "oil", "water"}:
            continue
        if key not in perishables:
            perishables[key] = raw_name
    return perishables


def build_zero_waste_week_plan(
    chef_conn: sqlite3.Connection,
    *,
    start_date: str,
    days: int = 5,
    max_minutes: Optional[int] = None,
    max_calories: Optional[int] = None,
    preferred_ingredients: Optional[List[str]] = None,
    scope: str = "all",
) -> Dict[str, Any]:
    try:
        base_dt = datetime.strptime((start_date or "").strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        base_dt = datetime.now(ZoneInfo("America/New_York")).date()
    day_count = max(1, min(14, int(days)))
    date_list = [(base_dt + timedelta(days=i)).isoformat() for i in range(day_count)]

    settings = get_chef_settings(chef_conn)
    servings = int(settings.get("default_servings") or 4)
    pantry_tokens: set[str] = set()
    for p in settings.get("pantry_staples") or DEFAULT_PANTRY_STAPLES:
        pantry_tokens.update(canonicalize_ingredient_tokens(p))
    # Exclude non-spoilable kitchen staples from overlap bonuses
    pantry_tokens.update({"garlic", "onion", "butter", "egg", "lemon", "oil"})

    where: List[str] = ["r.category = 'Dinner'"]
    params: List[Any] = []
    sc = (scope or "all").strip().lower()
    if sc == "editorial":
        _append_common_filters(
            where,
            params,
            alias="r",
            quality_tier="editorial",
            max_minutes=max_minutes,
            max_calories=max_calories,
        )
    else:
        _append_common_filters(
            where,
            params,
            alias="r",
            scope=sc,
            max_minutes=max_minutes,
            max_calories=max_calories,
        )

    where_sql = " WHERE " + " AND ".join(where)
    rows = chef_conn.execute(
        f"""
        SELECT r.* FROM chef_recipes r
        {where_sql}
        ORDER BY r.favorite DESC,
                 CASE WHEN LOWER(r.source_domain) != '' THEN 0 ELSE 1 END,
                 r.cook_count DESC,
                 COALESCE(r.rating, 0) DESC,
                 r.id ASC
        LIMIT 350
        """,
        params,
    ).fetchall()

    pool: List[Dict[str, Any]] = []
    for row in rows:
        rec = _row_to_recipe(row)
        if 3 <= len(rec["ingredients"]) <= 18 and len(rec["steps"]) >= 1:
            pool.append(rec)

    if not pool:
        # Broaden if strict filters yielded too few Dinners
        fallback_rows = chef_conn.execute(
            "SELECT * FROM chef_recipes ORDER BY favorite DESC, id ASC LIMIT 200"
        ).fetchall()
        pool = [_row_to_recipe(r) for r in fallback_rows]

    pref_tokens: set[str] = set()
    for pi in preferred_ingredients or []:
        pref_tokens.update(canonicalize_ingredient_tokens(pi))

    enriched_pool: List[Dict[str, Any]] = []
    for rec in pool:
        perish = _perishable_items_for_recipe(rec, pantry_tokens)
        prot = _primary_protein_for_recipe(rec)
        all_toks = set()
        for ing in rec["ingredients"]:
            all_toks.update(canonicalize_ingredient_tokens(ing["item"]))
        pref_hits = len(all_toks & pref_tokens) if pref_tokens else 0
        enriched_pool.append(
            {
                "rec": rec,
                "perish_keys": set(perish.keys()),
                "perish_labels": perish,
                "protein": prot,
                "pref_hits": pref_hits,
                "fav": 1 if rec["favorite"] else 0,
                "editorial": 1 if rec.get("source_domain") in EDITORIAL_DOMAINS else 0,
            }
        )

    chosen: List[Dict[str, Any]] = []
    used_ids: set[int] = set()
    chosen_perishables: set[str] = set()
    prev_protein = ""

    for day_idx in range(day_count):
        best_item: Optional[Dict[str, Any]] = None
        best_score = -10_000.0
        for cand in enriched_pool:
            rec = cand["rec"]
            if rec["id"] in used_ids:
                continue
            overlap = len(cand["perish_keys"] & chosen_perishables)
            weeknight_penalty = 2.0 if (day_idx < 4 and rec["total_minutes"] > 45) else 0.0
            protein_penalty = 3.0 if (prev_protein and cand["protein"] == prev_protein) else 0.0
            score = (
                overlap * 3.5
                + cand["pref_hits"] * 2.5
                + cand["fav"] * 2.0
                + cand["editorial"] * 1.5
                - weeknight_penalty
                - protein_penalty
            )
            if score > best_score:
                best_score = score
                best_item = cand

        if best_item is None and pool:
            best_item = enriched_pool[day_idx % len(enriched_pool)]
        if best_item is None:
            break

        used_ids.add(best_item["rec"]["id"])
        chosen.append(best_item)
        chosen_perishables.update(best_item["perish_keys"])
        prev_protein = best_item["protein"]

    # Build shared perishables report + entry list
    perish_usage: Dict[str, List[str]] = {}
    perish_display: Dict[str, str] = {}
    unique_ings: set[str] = set()
    entries: List[Dict[str, Any]] = []

    for idx, item in enumerate(chosen):
        rec = item["rec"]
        for pkey, plabel in item["perish_labels"].items():
            perish_display.setdefault(pkey, plabel)
            perish_usage.setdefault(pkey, []).append(rec["title"])
        for ing in rec["ingredients"]:
            toks = canonicalize_ingredient_tokens(ing["item"])
            unique_ings.add(toks[-1] if toks else ing["item"].lower())

        shared_with_others = [k for k in item["perish_keys"] if len(perish_usage.get(k, [])) > 0]
        note_str = (
            f"Zero-waste shares: {', '.join(shared_with_others[:3])}"
            if idx > 0 and shared_with_others
            else "Zero-waste anchor meal"
        )
        entries.append(
            {
                "plan_date": date_list[idx],
                "meal_slot": "dinner",
                "recipe_id": rec["id"],
                "custom_title": "",
                "servings": servings,
                "prep_reminder_time": "16:30" if rec["cook_minutes"] >= 45 else "",
                "prep_reminder_text": f"Prep ingredients for {rec['title']}" if rec["cook_minutes"] >= 45 else "",
                "notes": note_str,
                "recipe": rec,
            }
        )

    shared_perishables = [
        {
            "ingredient": perish_display[k],
            "count": len(titles),
            "recipe_titles": titles,
        }
        for k, titles in perish_usage.items()
        if len(titles) >= 2
    ]
    shared_perishables.sort(key=lambda x: (-x["count"], x["ingredient"]))

    summary = (
        f"Planned {len(entries)} dinners sharing {len(shared_perishables)} perishable ingredient(s) "
        f"across {len(unique_ings)} total unique grocery items."
    )
    return {
        "entries": entries,
        "shared_perishables": shared_perishables[:12],
        "estimated_unique_groceries": len(unique_ings),
        "savings_summary": summary,
    }


def get_library_stats(conn: sqlite3.Connection) -> Dict[str, Any]:
    total = int(conn.execute("SELECT COUNT(*) FROM chef_recipes").fetchone()[0])
    p_ph = ",".join("?" for _ in PERSONAL_SOURCE_TYPES)
    cookbook = int(
        conn.execute(
            f"""
            SELECT COUNT(*) FROM chef_recipes r
            WHERE r.favorite = 1 OR r.cook_count > 0 OR r.source_type IN ({p_ph})
               OR r.id IN (SELECT recipe_id FROM chef_collection_items)
            """,
            sorted(PERSONAL_SOURCE_TYPES),
        ).fetchone()[0]
    )
    with_cal = int(conn.execute("SELECT COUNT(*) FROM chef_recipes WHERE calories IS NOT NULL").fetchone()[0])
    with_img = int(
        conn.execute(
            "SELECT COUNT(*) FROM chef_recipes WHERE LENGTH(image_url) > 0 AND LOWER(image_url) NOT LIKE '%og-default%'"
        ).fetchone()[0]
    )
    fts_cnt = int(conn.execute("SELECT COUNT(*) FROM chef_recipes_fts").fetchone()[0])
    ri_cnt = int(conn.execute("SELECT COUNT(*) FROM chef_recipe_ingredients").fetchone()[0])
    ed_ph = ",".join("?" for _ in EDITORIAL_DOMAINS)
    editorial = int(
        conn.execute(
            f"SELECT COUNT(*) FROM chef_recipes WHERE LOWER(source_domain) IN ({ed_ph})",
            sorted(EDITORIAL_DOMAINS),
        ).fetchone()[0]
    )
    top_cuisines = [
        {"value": str(r[0]), "count": int(r[1])}
        for r in conn.execute(
            "SELECT cuisine, COUNT(*) AS c FROM chef_recipes WHERE LENGTH(cuisine) > 0 GROUP BY cuisine ORDER BY c DESC LIMIT 20"
        ).fetchall()
    ]
    top_sources = [
        {"value": str(r[0]), "count": int(r[1])}
        for r in conn.execute(
            "SELECT source_domain, COUNT(*) AS c FROM chef_recipes WHERE LENGTH(source_domain) > 0 GROUP BY source_domain ORDER BY c DESC LIMIT 20"
        ).fetchall()
    ]
    categories = [
        {"value": str(r[0]), "count": int(r[1])}
        for r in conn.execute(
            "SELECT category, COUNT(*) AS c FROM chef_recipes GROUP BY category ORDER BY c DESC LIMIT 12"
        ).fetchall()
    ]
    return {
        "total_recipes": total,
        "cookbook_count": cookbook,
        "library_count": max(0, total - cookbook),
        "with_calories_count": with_cal,
        "with_image_count": with_img,
        "indexed_fts_count": fts_cnt,
        "indexed_ingredient_rows": ri_cnt,
        "editorial_count": editorial,
        "top_cuisines": top_cuisines,
        "top_sources": top_sources,
        "categories": categories,
    }


def _query_diverse_shelf(
    conn: sqlite3.Connection,
    where_clauses: List[str],
    params: List[Any],
    *,
    limit: int = 8,
    dinners_only: bool = False,
    enforce_min_ingredients: bool = True,
) -> List[Dict[str, Any]]:
    ed_ph = ",".join("?" for _ in EDITORIAL_DOMAINS)
    where_sql = (" WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
    rows = conn.execute(
        f"""
        SELECT r.* FROM chef_recipes r
        {where_sql}
        ORDER BY r.favorite DESC,
                 CASE WHEN LENGTH(r.image_url) > 0 AND LOWER(r.image_url) NOT LIKE '%og-default%' THEN 0 ELSE 1 END,
                 CASE WHEN LOWER(r.source_domain) IN ({ed_ph}) THEN 0 ELSE 1 END,
                 RANDOM()
        LIMIT 140
        """,
        [*params, *sorted(EDITORIAL_DOMAINS)],
    ).fetchall()
    recs = [_row_to_recipe(r) for r in rows]
    if dinners_only:
        recs = [r for r in recs if _is_dinner_entree_recipe(r, enforce_min_ingredients=enforce_min_ingredients)]
    return _diversify_recipe_list(recs, limit=limit)


def get_discovery_shelves(conn: sqlite3.Connection) -> Dict[str, Any]:
    total_in_db = int(conn.execute("SELECT COUNT(*) FROM chef_recipes").fetchone()[0])
    enforce_min = total_in_db > 50
    ed_ph = ",".join("?" for _ in EDITORIAL_DOMAINS)

    comfort_classics = _query_diverse_shelf(
        conn,
        [
            "r.category = 'Dinner'",
            "(LOWER(r.title) LIKE '%chicken%' OR LOWER(r.title) LIKE '%beef%' "
            "OR LOWER(r.title) LIKE '%pasta%' OR LOWER(r.title) LIKE '%meatball%' "
            "OR LOWER(r.title) LIKE '%casserole%' OR LOWER(r.title) LIKE '%pot pie%' "
            "OR LOWER(r.title) LIKE '%stroganoff%' OR LOWER(r.title) LIKE '%lasagna%' "
            "OR LOWER(r.title) LIKE '%chili%' OR LOWER(r.title) LIKE '%stew%')",
        ],
        [],
        dinners_only=True,
        enforce_min_ingredients=enforce_min,
    )
    one_pan = _query_diverse_shelf(
        conn,
        [
            "r.category = 'Dinner'",
            "(LOWER(r.title) LIKE '%skillet%' OR LOWER(r.title) LIKE '%dutch oven%' "
            "OR LOWER(r.title) LIKE '%sheet pan%' OR LOWER(r.title) LIKE '%cast iron%' "
            "OR LOWER(r.title) LIKE '%cast-iron%' OR LOWER(r.tags_json) LIKE '%one-pan%' "
            "OR LOWER(r.tags_json) LIKE '%cast-iron%')",
        ],
        [],
        dinners_only=True,
        enforce_min_ingredients=enforce_min,
    )
    global_flavor = _query_diverse_shelf(
        conn,
        [
            "r.category = 'Dinner'",
            "LOWER(r.cuisine) IN ('mexican', 'italian', 'asian', 'thai', 'indian', 'mediterranean', 'greek', 'japanese', 'korean', 'chinese', 'tex-mex')",
        ],
        [],
        dinners_only=True,
        enforce_min_ingredients=enforce_min,
    )
    editorial_picks = _query_diverse_shelf(
        conn,
        ["r.category = 'Dinner'", f"LOWER(r.source_domain) IN ({ed_ph})"],
        sorted(EDITORIAL_DOMAINS),
        dinners_only=True,
        enforce_min_ingredients=enforce_min,
    )
    cookbook = search_recipes_indexed(conn, scope="cookbook", limit=8)

    shelves = [
        {"id": "weeknight_comfort", "title": "Weeknight Comfort Classics", "subtitle": "Hearty chicken, beef, pasta, skillet & casserole dinners", "recipes": comfort_classics},
        {"id": "one_pan_hearth", "title": "Skillet & Dutch Oven", "subtitle": "Cast-iron, sheet-pan, skillet & Dutch oven dinners", "recipes": one_pan},
        {"id": "global_flavor", "title": "Global Flavor", "subtitle": "Mexican, Italian, Asian, Thai, Indian & Mediterranean dinners", "recipes": global_flavor},
        {"id": "editorial_picks", "title": "Editorial Classics", "subtitle": "Serious Eats, BBC Good Food, NYT Cooking, Epicurious & Food52 dinners", "recipes": editorial_picks},
        {"id": "cookbook_favorites", "title": "My Cookbook", "subtitle": "Your favorites, cooked hits & personal imports", "recipes": cookbook},
    ]
    return {"shelves": shelves}


def spin_recipe_roulette(
    conn: sqlite3.Connection,
    *,
    category: str = "",
    cuisine: str = "",
    max_minutes: Optional[int] = None,
    max_calories: Optional[int] = None,
    quality_tier: str = "all",
    count: int = 3,
) -> Dict[str, Any]:
    safe_cnt = max(1, min(12, int(count)))
    total_in_db = int(conn.execute("SELECT COUNT(*) FROM chef_recipes").fetchone()[0])
    where: List[str] = []
    params: List[Any] = []
    _append_common_filters(
        where,
        params,
        alias="r",
        category=category,
        cuisine=cuisine,
        quality_tier=quality_tier,
        max_minutes=max_minutes,
        max_calories=max_calories,
    )
    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    is_dinner = (category or "").strip().lower() == "dinner"
    fetch_lim = safe_cnt * 8 if is_dinner else safe_cnt
    rows = conn.execute(
        f"SELECT r.* FROM chef_recipes r{where_sql} ORDER BY RANDOM() LIMIT ?",
        [*params, fetch_lim],
    ).fetchall()
    recs = [_row_to_recipe(r) for r in rows]
    if is_dinner:
        filtered = [r for r in recs if _is_dinner_entree_recipe(r, enforce_min_ingredients=(total_in_db > 50))]
        recs = filtered[:safe_cnt] if len(filtered) >= safe_cnt else (filtered + [r for r in recs if r not in filtered])[:safe_cnt]
    return {"recipes": recs[:safe_cnt]}


def _extract_distinctive_tokens_for_recipe(rec: Dict[str, Any]) -> Tuple[set[str], Dict[str, str]]:
    """Return (distinctive_tokens, token_to_label) for a recipe's ingredients."""
    primary_toks: set[str] = set()
    fallback_toks: set[str] = set()
    tok_labels: Dict[str, str] = {}
    very_common = {"salt", "pepper", "water"}

    for ing in rec.get("ingredients") or []:
        raw_item = str(ing.get("item") or "").strip()
        if not raw_item:
            continue
        toks = canonicalize_ingredient_tokens(raw_item)
        for tok in toks:
            if " " in tok:
                # Keep short multi-word phrase if it contains at least one non-micro word
                parts = tok.split()
                if any(p not in _SIMILAR_MICRO_TOKENS for p in parts):
                    primary_toks.add(tok)
                    tok_labels.setdefault(tok, tok)
            elif tok not in _SIMILAR_MICRO_TOKENS and len(tok) >= 3:
                primary_toks.add(tok)
                tok_labels.setdefault(tok, tok)
            elif tok not in very_common and len(tok) >= 3:
                fallback_toks.add(tok)
                tok_labels.setdefault(tok, tok)

    if len(primary_toks) < 2:
        return primary_toks | fallback_toks, tok_labels
    return primary_toks, tok_labels


def find_similar_recipes(
    conn: sqlite3.Connection,
    recipe_id: int,
    *,
    limit: int = 8,
    use_pantry: bool = True,
    include_staples: bool = True,
) -> Optional[Dict[str, Any]]:
    from .db import list_pantry_items
    from .pantry_matching import match_ingredient_against_pantry

    source = get_recipe(conn, int(recipe_id))
    if source is None:
        return None

    safe_limit = max(1, min(24, int(limit)))
    total_in_db = int(conn.execute("SELECT COUNT(*) FROM chef_recipes").fetchone()[0])
    src_cat = str(source.get("category") or "").strip()
    src_cuisine = str(source.get("cuisine") or "").strip()
    src_cuisine_low = src_cuisine.lower()
    src_is_entree = src_cat == "Dinner" and _is_dinner_entree_recipe(source, enforce_min_ingredients=(total_in_db > 50))
    src_tags = {str(t).strip().lower() for t in (source.get("tags") or []) if str(t).strip()}
    src_title_words = {
        w for w in _ALPHA_WORD_RE.findall((source.get("title") or "").lower())
        if len(w) >= 3 and w not in _SIMILAR_TITLE_STOPWORDS
    }

    src_distinctive, src_tok_labels = _extract_distinctive_tokens_for_recipe(source)
    single_query_toks = sorted([t for t in src_distinctive if " " not in t])[:20]
    phrase_query_toks = sorted([t for t in src_distinctive if " " in t])[:12]
    query_toks = phrase_query_toks + single_query_toks

    ensure_index_ready(conn)
    ri_cnt = int(conn.execute("SELECT COUNT(*) FROM chef_recipe_ingredients").fetchone()[0])

    cand_map: Dict[int, Dict[str, Any]] = {}
    if query_toks and ri_cnt > 0:
        tok_ph = ",".join("?" for _ in query_toks)
        where_parts = ["r.id != ?", f"ri.token IN ({tok_ph})"]
        q_params: List[Any] = [int(recipe_id), *query_toks]
        if src_cat:
            where_parts.append("r.category = ?")
            q_params.append(src_cat)
        order_cuisine = "0"
        if src_cuisine_low:
            order_cuisine = "CASE WHEN LOWER(r.cuisine) = ? THEN 0 ELSE 1 END"
            q_params.append(src_cuisine_low)
        ed_ph = ",".join("?" for _ in EDITORIAL_DOMAINS)
        q_params.extend(sorted(EDITORIAL_DOMAINS))
        sql = (
            "SELECT r.*, COUNT(DISTINCT ri.token) AS shared_cnt "
            "FROM chef_recipe_ingredients ri "
            "JOIN chef_recipes r ON r.id = ri.recipe_id "
            f"WHERE {' AND '.join(where_parts)} "
            "GROUP BY r.id "
            f"ORDER BY shared_cnt DESC, {order_cuisine}, "
            "CASE WHEN LENGTH(r.image_url) > 0 AND LOWER(r.image_url) NOT LIKE '%og-default%' THEN 0 ELSE 1 END, "
            f"CASE WHEN LOWER(r.source_domain) IN ({ed_ph}) THEN 0 ELSE 1 END "
            "LIMIT 350"
        )
        for row in conn.execute(sql, q_params).fetchall():
            rec = _row_to_recipe(row)
            cand_map[int(rec["id"])] = rec

    if len(cand_map) < safe_limit * 2 and (src_cuisine_low or src_title_words):
        if src_cuisine_low:
            sup_sql = "SELECT * FROM chef_recipes WHERE id != ? AND LOWER(cuisine) = ?"
            sup_params: List[Any] = [int(recipe_id), src_cuisine_low]
            if src_cat:
                sup_sql += " AND category = ?"
                sup_params.append(src_cat)
            sup_sql += " ORDER BY favorite DESC, RANDOM() LIMIT 60"
            for row in conn.execute(sup_sql, sup_params).fetchall():
                rid = int(row["id"])
                if rid not in cand_map:
                    cand_map[rid] = _row_to_recipe(row)
        if src_title_words and ri_cnt > 0:
            title_q = " ".join(sorted(src_title_words)[:4])
            for rec in search_recipes_indexed(conn, q=title_q, category=src_cat, limit=40):
                rid = int(rec["id"])
                if rid != int(recipe_id) and rid not in cand_map:
                    cand_map[rid] = rec

    scored: List[Dict[str, Any]] = []
    for rec in cand_map.values():
        if src_is_entree and not _is_dinner_entree_recipe(rec, enforce_min_ingredients=(total_in_db > 50)):
            continue
        cand_distinctive, _ = _extract_distinctive_tokens_for_recipe(rec)
        shared_toks = src_distinctive & cand_distinctive
        # Prefer showing concise tokens cleanly (skip verbose Kaggle measurement phrases & redundant single words)
        shared_sorted = sorted(shared_toks, key=lambda t: (0 if " " in t else 1, -len(t)))
        shared_display: List[str] = []
        covered_words: set[str] = set()
        for tok in shared_sorted:
            if len(tok) > 24 or len(tok.split()) > 3:
                continue
            parts = set(tok.split())
            if len(parts) == 1 and tok in covered_words:
                continue
            shared_display.append(src_tok_labels.get(tok, tok))
            covered_words.update(parts)
        if not shared_display:
            for tok in sorted(shared_toks, key=len):
                if len(tok.split()) == 1:
                    shared_display.append(src_tok_labels.get(tok, tok))
                    if len(shared_display) >= 3:
                        break

        cand_cuisine_low = str(rec.get("cuisine") or "").strip().lower()
        same_cuisine = bool(src_cuisine_low and cand_cuisine_low == src_cuisine_low)
        same_category = bool(src_cat and str(rec.get("category") or "").strip() == src_cat)
        cand_title_words = {
            w for w in _ALPHA_WORD_RE.findall((rec.get("title") or "").lower())
            if len(w) >= 3 and w not in _SIMILAR_TITLE_STOPWORDS
        }
        shared_title = src_title_words & cand_title_words
        cand_tags = {str(t).strip().lower() for t in (rec.get("tags") or []) if str(t).strip()}
        shared_tags = src_tags & cand_tags

        if not shared_toks and not (same_cuisine and (shared_title or shared_tags)):
            continue

        union_sz = max(1, len(src_distinctive | cand_distinctive))
        jaccard = len(shared_toks) / union_sz
        has_photo = bool(rec.get("image_url") and "og-default" not in str(rec.get("image_url")).lower())
        is_editorial = str(rec.get("source_domain") or "").lower() in EDITORIAL_DOMAINS
        score = (
            len(shared_toks) * 3.0
            + jaccard * 6.0
            + (3.5 if same_cuisine else 0.0)
            + (2.0 if same_category else 0.0)
            + len(shared_title) * 2.5
            + len(shared_tags) * 1.0
            + (0.8 if has_photo else 0.0)
            + (0.6 if is_editorial else 0.0)
            + (0.5 if rec.get("favorite") else 0.0)
        )
        scored.append(
            {
                "recipe": rec,
                "similarity_score": round(score, 2),
                "shared_ingredients": shared_display[:4],
                "_same_cuisine": same_cuisine,
                "_shared_title": sorted(shared_title),
            }
        )

    scored.sort(key=lambda x: (-x["similarity_score"], int(x["recipe"]["id"])))
    top_scored = scored[: min(len(scored), max(30, safe_limit * 4))]

    settings = get_chef_settings(conn)
    staple_terms = [
        str(p).strip().lower()
        for p in (settings.get("pantry_staples") or DEFAULT_PANTRY_STAPLES)
        if str(p).strip()
    ]
    pantry_entries: List[Dict[str, Any]] = []
    if use_pantry:
        try:
            raw_pantry = list_pantry_items(conn)
            pantry_entries = [it for it in raw_pantry if it.get("is_cooking_ingredient", True)]
        except Exception:
            pantry_entries = []

    enriched: List[Dict[str, Any]] = []
    for item in top_scored:
        rec = item["recipe"]
        req_ings = [ing["item"] for ing in (rec.get("ingredients") or []) if not ing.get("optional")]
        have_cnt = 0
        missing: List[str] = []
        for r_item in req_ings:
            kind, _ = match_ingredient_against_pantry(
                r_item,
                user_terms=[],
                pantry_entries=pantry_entries,
                staple_terms=staple_terms,
                use_pantry=use_pantry,
                include_staples=include_staples,
            )
            if kind in ("pantry", "staple", "user"):
                have_cnt += 1
            else:
                missing.append(r_item)
        total_req = max(1, have_cnt + len(missing))
        match_pct = min(100, round((have_cnt / total_req) * 100)) if (use_pantry or include_staples) else 0

        reason_parts: List[str] = []
        if item["_same_cuisine"] and rec.get("cuisine"):
            reason_parts.append(str(rec["cuisine"]))
        if item["shared_ingredients"]:
            reason_parts.append(f"shares {', '.join(item['shared_ingredients'][:3])}")
        elif item["_shared_title"]:
            reason_parts.append(f"similar to {', '.join(item['_shared_title'][:2])}")
        reason = " · ".join(reason_parts) if reason_parts else "Similar flavor profile"

        enriched.append(
            {
                "recipe": rec,
                "similarity_score": item["similarity_score"],
                "shared_ingredients": item["shared_ingredients"],
                "reason": reason,
                "match_pct": match_pct,
                "missing_count": len(missing),
                "missing_ingredients": missing[:6],
            }
        )

    final_list = _diversify_match_list(enriched, limit=safe_limit)
    return {
        "source_recipe_id": int(source["id"]),
        "source_title": source["title"],
        "similar": final_list,
    }
