from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
import json
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from .db import (
    DEFAULT_PANTRY_STAPLES,
    _row_to_recipe,
    get_chef_settings,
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
    line_tokens = set(canonicalize_ingredient_tokens(item_lower))
    for u in user_phrases:
        if u in item_lower or item_lower in u:
            return "user"
    if user_tokens and (line_tokens & user_tokens):
        return "user"
    if use_pantry:
        for p in pantry_phrases:
            if p in item_lower or item_lower in p:
                return "pantry"
        if pantry_tokens and (line_tokens & pantry_tokens):
            return "pantry"
    return "missing"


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
    limit: int = 12,
) -> Dict[str, Any]:
    total_in_db = int(chef_conn.execute("SELECT COUNT(*) FROM chef_recipes").fetchone()[0])
    settings = get_chef_settings(chef_conn)
    pantry_list = settings.get("pantry_staples") or DEFAULT_PANTRY_STAPLES
    clean_ings = [str(x).strip().lower() for x in ingredients if str(x).strip()]

    user_tokens: set[str] = set()
    for ing in clean_ings:
        user_tokens.update(canonicalize_ingredient_tokens(ing))

    pantry_phrases = [p.strip().lower() for p in pantry_list if str(p).strip()]
    pantry_tokens: set[str] = set()
    if use_pantry:
        try:
            live_rows = chef_conn.execute("SELECT item_name FROM chef_pantry_items").fetchall()
            for lr in live_rows:
                nm = str(lr["item_name"] or "").strip().lower()
                if nm:
                    pantry_phrases.append(nm)
        except Exception:
            pass
        for p in pantry_phrases:
            pantry_tokens.update(canonicalize_ingredient_tokens(p))

    ensure_index_ready(chef_conn)
    ri_cnt = int(chef_conn.execute("SELECT COUNT(*) FROM chef_recipe_ingredients").fetchone()[0])

    candidates: List[Dict[str, Any]] = []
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
        tok_ph = ",".join("?" for _ in user_tokens)
        where_extra = (" AND " + " AND ".join(where)) if where else ""
        sql = (
            "SELECT r.*, COUNT(DISTINCT ri.token) AS hit_cnt "
            "FROM chef_recipe_ingredients ri "
            "JOIN chef_recipes r ON r.id = ri.recipe_id "
            f"WHERE ri.token IN ({tok_ph}){where_extra} "
            "GROUP BY r.id "
            "ORDER BY hit_cnt DESC, r.favorite DESC, COALESCE(r.rating, 0) DESC, r.id DESC "
            "LIMIT 350"
        )
        rows = chef_conn.execute(sql, [*sorted(user_tokens), *params]).fetchall()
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
        if not cuisine and not favorite_only:
            div_where.append("r.category = 'Dinner'")
        div_sql = (
            "SELECT r.* FROM chef_recipes r"
            + (" WHERE " + " AND ".join(div_where) if div_where else "")
            + f" ORDER BY CASE WHEN LENGTH(r.image_url) > 0 AND LOWER(r.image_url) NOT LIKE '%og-default%' THEN 0 ELSE 1 END, "
            f"CASE WHEN LOWER(r.source_domain) IN ({ed_ph}) THEN 0 ELSE 1 END, RANDOM() LIMIT 80"
        )
        div_rows = chef_conn.execute(div_sql, [*div_params, *sorted(EDITORIAL_DOMAINS)]).fetchall()
        pool.extend(_row_to_recipe(r) for r in div_rows)
        candidates = _diversify_recipe_list(pool, limit=max(12, int(limit)))
    elif not clean_ings:
        candidates = search_recipes_indexed(
            chef_conn,
            q=mood.strip(),
            scope=scope,
            cuisine=cuisine,
            favorite_only=favorite_only,
            max_minutes=max_minutes,
            max_calories=max_calories,
            min_protein=min_protein,
            limit=60,
        )
    else:
        candidates = list_recipes(chef_conn, limit=2500)

    mood_tokens = [w for w in _ALPHA_WORD_RE.findall((mood or "").lower()) if len(w) >= 3]
    vault_matches: List[Dict[str, Any]] = []

    for rec in candidates:
        if favorite_only and not rec["favorite"]:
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
        missing: List[str] = []
        for r_item in rec_ings:
            kind = _score_ingredient_line(
                r_item.lower(),
                clean_ings,
                user_tokens,
                pantry_phrases,
                pantry_tokens,
                use_pantry,
            )
            if kind == "user":
                matched.append(r_item)
            elif kind == "pantry":
                pantry_matched.append(r_item)
            else:
                missing.append(r_item)

        if clean_ings and not matched:
            continue

        total_req = max(1, len(matched) + len(pantry_matched) + len(missing))
        pct = round(((len(matched) + len(pantry_matched)) / total_req) * 100) if (clean_ings or use_pantry) else 0
        blob = f"{rec['title']} {rec['cuisine']} {' '.join(rec['tags'])}".lower()
        mood_bonus = sum(1 for mt in mood_tokens if mt in blob)

        vault_matches.append(
            {
                "recipe": rec,
                "match_pct": min(100, pct),
                "matched_count": len(matched),
                "matched_ingredients": matched,
                "pantry_matched": pantry_matched,
                "missing_ingredients": missing[:8],
                "missing_count": len(missing),
                "_mood_bonus": mood_bonus,
            }
        )

    vault_matches.sort(
        key=lambda m: (
            m["matched_count"],
            m["match_pct"],
            -m["missing_count"],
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

    return {
        "matches": vault_matches[: max(1, min(24, int(limit)))],
        "searched_count": total_in_db,
        "pantry_used": bool(use_pantry),
    }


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
        LIMIT 120
        """,
        [*params, *sorted(EDITORIAL_DOMAINS)],
    ).fetchall()
    return _diversify_recipe_list([_row_to_recipe(r) for r in rows], limit=limit)


def get_discovery_shelves(conn: sqlite3.Connection) -> Dict[str, Any]:
    weeknight_30 = _query_diverse_shelf(
        conn, ["r.category = 'Dinner'", "(r.prep_minutes + r.cook_minutes) <= 30"], []
    )
    high_protein = _query_diverse_shelf(
        conn,
        ["r.category = 'Dinner'", "r.calories IS NOT NULL", "r.calories <= 600", "r.protein_g IS NOT NULL", "r.protein_g >= 30"],
        [],
    )
    ed_ph = ",".join("?" for _ in EDITORIAL_DOMAINS)
    editorial_picks = _query_diverse_shelf(
        conn, [f"LOWER(r.source_domain) IN ({ed_ph})"], sorted(EDITORIAL_DOMAINS)
    )
    one_pan = _query_diverse_shelf(
        conn,
        [
            "(LOWER(r.title) LIKE '%skillet%' OR LOWER(r.title) LIKE '%dutch oven%' "
            "OR LOWER(r.title) LIKE '%sheet pan%' OR LOWER(r.title) LIKE '%cast iron%' "
            "OR LOWER(r.title) LIKE '%cast-iron%' OR LOWER(r.tags_json) LIKE '%one-pan%' "
            "OR LOWER(r.tags_json) LIKE '%cast-iron%')"
        ],
        [],
    )
    cookbook = search_recipes_indexed(conn, scope="cookbook", limit=8)

    shelves = [
        {"id": "weeknight_30", "title": "30-Min Weeknight Winners", "subtitle": "Fast dinners ready in 30 minutes or less", "recipes": weeknight_30},
        {"id": "high_protein_lean", "title": "High-Protein Under 600 kcal", "subtitle": "30g+ protein per serving powered by offline USDA nutrition", "recipes": high_protein},
        {"id": "editorial_picks", "title": "Editorial Classics", "subtitle": "Serious Eats, BBC Good Food, NYT Cooking, Epicurious & Food52", "recipes": editorial_picks},
        {"id": "one_pan_hearth", "title": "Cast-Iron & Dutch Oven", "subtitle": "Built for your specialty skillet, Dutch oven & sheet pans", "recipes": one_pan},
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
    rows = conn.execute(
        f"SELECT r.* FROM chef_recipes r{where_sql} ORDER BY RANDOM() LIMIT ?",
        [*params, safe_cnt],
    ).fetchall()
    return {"recipes": [_row_to_recipe(r) for r in rows]}
