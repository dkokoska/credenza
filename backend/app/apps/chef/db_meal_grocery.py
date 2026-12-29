from datetime import datetime, timezone
import json
import re
import sqlite3
import sys
from typing import Any, Dict, List, Optional

def _cdb():
    mod = sys.modules.get("app.apps.chef.db")
    if mod is None:
        from . import db as mod  # type: ignore[no-redef]
    return mod


def _hydrate_meal_plan_rows(conn: sqlite3.Connection, rows: List[sqlite3.Row]) -> List[Dict[str, Any]]:
    recipe_ids = {int(r["recipe_id"]) for r in rows if r["recipe_id"] is not None}
    recipe_map: Dict[int, Dict[str, Any]] = {}
    if recipe_ids:
        placeholders = ",".join("?" for _ in recipe_ids)
        for rr in conn.execute(
            f"SELECT * FROM chef_recipes WHERE id IN ({placeholders})",
            sorted(recipe_ids),
        ).fetchall():
            recipe_map[int(rr["id"])] = _cdb()._row_to_recipe(rr)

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
    rotation = [_cdb()._row_to_recipe(r) for r in rotation_rows if int(r["id"]) not in active_recipe_ids]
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
                rotation.append(_cdb()._row_to_recipe(r))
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
        _cdb().add_cook_log(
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
    return [_cdb()._row_to_grocery(r) for r in rows]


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
    norm_name, norm_unit = _cdb()._normalize_item_key(clean_name, unit)
    target_aisle = _cdb().classify_aisle(clean_name, aisle)
    now_iso = datetime.now(timezone.utc).isoformat()

    unchecked_rows = conn.execute(
        "SELECT * FROM chef_grocery_items WHERE checked = 0"
    ).fetchall()
    for row in unchecked_rows:
        r_name, r_unit = _cdb()._normalize_item_key(row["item_name"], row["unit"])
        if r_name == norm_name and r_unit == norm_unit:
            existing_amt = float(row["amount"]) if row["amount"] is not None else None
            if existing_amt is not None and amount is not None:
                new_amt: Optional[float] = round(existing_amt + float(amount), 3)
            elif amount is not None:
                new_amt = round(float(amount), 3)
            else:
                new_amt = existing_amt
            src_ids = _cdb()._loads_json_list(row["source_recipe_ids_json"])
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
            return _cdb()._row_to_grocery(updated)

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
    return _cdb()._row_to_grocery(row)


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
    target_aisle = _cdb().classify_aisle(clean_name, str(merged.get("aisle") or "Other"))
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
    return _cdb()._row_to_grocery(updated)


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
    rec = _cdb().get_recipe(conn, recipe_id)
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
    for aisle in _cdb().VALID_AISLES:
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
