from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

def _cdb():
    mod = sys.modules.get("app.apps.chef.db")
    if mod is None:
        from . import db as mod  # type: ignore[no-redef]
    return mod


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
        return [_cdb()._row_to_recipe(row) for row in rows]

    cur = conn.execute(sql, params)
    results: List[Dict[str, Any]] = []
    try:
        while len(results) < safe_limit:
            batch = cur.fetchmany(256)
            if not batch:
                break
            for row in batch:
                rec = _cdb()._row_to_recipe(row)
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
    logs = [_cdb()._row_to_cook_log(r) for r in log_rows]
    return _cdb()._row_to_recipe(row, logs=logs)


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
                "aisle": _cdb().classify_aisle(name, str(ing.get("aisle") or "Other")),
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
            dur = _cdb().parse_step_duration_seconds(inst)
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
                "aisle": _cdb().classify_aisle(name, str(ing.get("aisle") or "Other")),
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
            dur = _cdb().parse_step_duration_seconds(inst)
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
    if old_image_url.startswith(_cdb()._LOCAL_MEDIA_PREFIX) and old_image_url != new_image_url:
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
    if not url.startswith(_cdb()._LOCAL_MEDIA_PREFIX):
        return False
    fname = url[len(_cdb()._LOCAL_MEDIA_PREFIX) :].strip()
    if not fname or "/" in fname or "\\" in fname or not _cdb()._SAFE_MEDIA_FILENAME_RE.match(fname):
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
    target_root = (media_dir or _cdb().CHEF_MEDIA_DIR).resolve()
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
    """Remove stale files under _cdb().CHEF_MEDIA_DIR that are no longer referenced by recipes or cook logs."""
    target_dir = media_dir or _cdb().CHEF_MEDIA_DIR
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
        (f"{_cdb()._LOCAL_MEDIA_PREFIX}%",),
    ).fetchall():
        fname = str(row[0] or "")[len(_cdb()._LOCAL_MEDIA_PREFIX) :].strip()
        if fname:
            referenced.add(fname)
    for row in conn.execute(
        "SELECT photo_url FROM chef_cook_logs WHERE photo_url LIKE ?",
        (f"{_cdb()._LOCAL_MEDIA_PREFIX}%",),
    ).fetchall():
        fname = str(row[0] or "")[len(_cdb()._LOCAL_MEDIA_PREFIX) :].strip()
        if fname:
            referenced.add(fname)

    now = time.time()
    scanned = 0
    pruned_files: List[str] = []
    freed_bytes = 0

    for entry in sorted(target_dir.iterdir(), key=lambda p: p.name):
        if not entry.is_file() or entry.suffix.lower() not in _cdb()._IMAGE_EXTS:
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
        if old_image_url.startswith(_cdb()._LOCAL_MEDIA_PREFIX):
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
    return _cdb()._row_to_cook_log(row)


def delete_cook_log(conn: sqlite3.Connection, recipe_id: int, log_id: int) -> bool:
    cur = conn.execute(
        "DELETE FROM chef_cook_logs WHERE id = ? AND recipe_id = ?",
        (log_id, recipe_id),
    )
    conn.commit()
    return cur.rowcount > 0
