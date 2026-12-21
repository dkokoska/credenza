"""Keyless barcode product lookup (Open Food Facts + UPCitemdb) and local-vision barcode fallback."""

from __future__ import annotations

import re
import sqlite3
from typing import Any, Dict, List

import requests

from .db import (
    classify_aisle,
    classify_pantry_category,
    get_cached_barcode,
    infer_pantry_location,
    normalize_barcode,
    parse_product_quantity,
    upsert_cached_barcode,
)
from .ingest import _call_chef_vision_json, _image_bytes_to_jpeg
from .pantry_nutrition import (
    _fetch_usda_nutrition,
    _lookup_local_nutrition,
    empty_nutrition,
    extract_off_nutrition,
)

_HEADERS = {
    "User-Agent": "CredenzaChef/1.0 (local-kitchen-inventory)",
    "Accept": "application/json",
}


def _clean_product_title(name: str, brand: str) -> str:
    clean_name = re.sub(r"\s+", " ", (name or "").strip())
    clean_brand = re.sub(r"\s+", " ", (brand or "").split(",")[0].strip())
    if clean_name.isupper():
        clean_name = clean_name.title()
    if clean_brand and clean_brand.isupper():
        clean_brand = clean_brand.title()
    if clean_brand and clean_name:
        if clean_brand.lower() not in clean_name.lower():
            return f"{clean_brand} {clean_name}".strip()
        return clean_name
    return clean_name or clean_brand


def _infer_location_from_tags(tags: List[str], item_name: str, aisle: str) -> str:
    blob = " ".join(str(t).lower() for t in (tags or []))
    if any(k in blob for k in ("frozen", "ice-cream", "sorbets")):
        return "Freezer"
    if any(k in blob for k in ("spices", "herbs", "seasonings", "culinary-oils", "oils-and-fats")):
        return "Spice Rack"
    if any(
        k in blob
        for k in (
            "canned",
            "soups",
            "pasta",
            "cereals",
            "snacks",
            "sauces",
            "condiments",
            "grains",
            "rice",
            "beans",
            "legumes",
            "broths",
            "flours",
        )
    ):
        return "Pantry"
    if any(
        k in blob
        for k in (
            "dairy",
            "milk",
            "cheese",
            "yogurt",
            "butter",
            "cream",
            "eggs",
            "meat",
            "poultry",
            "seafood",
            "fish",
            "deli",
            "fresh-vegetables",
            "fresh-fruits",
        )
    ):
        return "Fridge"
    return infer_pantry_location(item_name, aisle)


def lookup_barcode_product(
    conn: sqlite3.Connection,
    raw_barcode: str,
    *,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    code = normalize_barcode(raw_barcode)
    cached = get_cached_barcode(conn, code)
    if cached is not None and not force_refresh:
        needs_off_enrich = (
            cached.get("source") == "openfoodfacts"
            and cached.get("calories") is None
            and not str(cached.get("nutrition_source") or "").strip()
        )
        if not needs_off_enrich:
            return {"found": True, "cached": True, **cached}

    # 1. Open Food Facts (keyless, fast, good food quantity, nutrition & category tags)
    try:
        resp = requests.get(
            f"https://world.openfoodfacts.org/api/v2/product/{code}.json",
            headers=_HEADERS,
            timeout=8,
        )
        resp.encoding = "utf-8"
        if resp.status_code == 200:
            payload = resp.json()
            if payload.get("status") == 1 and isinstance(payload.get("product"), dict):
                prod = payload["product"]
                raw_name = str(
                    prod.get("product_name")
                    or prod.get("product_name_en")
                    or prod.get("generic_name")
                    or ""
                ).strip()
                raw_brand = str(prod.get("brands") or "").strip()
                title = _clean_product_title(raw_name, raw_brand)
                if title:
                    amt, unit = parse_product_quantity(str(prod.get("quantity") or ""))
                    aisle = classify_aisle(title)
                    cats = prod.get("categories_tags") or []
                    cat_list = cats if isinstance(cats, list) else []
                    location = _infer_location_from_tags(cat_list, title, aisle)
                    pantry_cat = classify_pantry_category(title, tags=cat_list, aisle=aisle)
                    img = str(prod.get("image_front_small_url") or prod.get("image_url") or "").strip()
                    nut = extract_off_nutrition(prod)
                    if not nut.get("nutrition_source"):
                        nut["nutrition_source"] = "none"
                    saved = upsert_cached_barcode(
                        conn,
                        barcode=code,
                        item_name=title,
                        brand=raw_brand.split(",")[0].strip(),
                        amount=amt,
                        unit=unit,
                        aisle=aisle,
                        category=pantry_cat,
                        location=location,
                        image_url=img,
                        source="openfoodfacts",
                        **nut,
                    )
                    return {"found": True, "cached": False, **saved}
    except Exception:
        pass

    # If we were only trying to enrich an existing cached OFF row and network failed, return cached row cleanly
    if cached is not None and not force_refresh:
        return {"found": True, "cached": True, **cached}

    # 2. UPCitemdb Trial API fallback (keyless, covers US grocery SKUs missed by OFF)
    try:
        resp = requests.get(
            "https://api.upcitemdb.com/prod/trial/lookup",
            params={"upc": code},
            headers=_HEADERS,
            timeout=8,
        )
        resp.encoding = "utf-8"
        if resp.status_code == 200:
            payload = resp.json()
            items = payload.get("items") or []
            if isinstance(items, list) and items:
                first = items[0] if isinstance(items[0], dict) else {}
                raw_name = str(first.get("title") or "").strip()
                raw_brand = str(first.get("brand") or "").strip()
                title = _clean_product_title(raw_name, raw_brand)
                if title:
                    qty_source = str(first.get("size") or first.get("weight") or raw_name or "")
                    amt, unit = parse_product_quantity(qty_source)
                    aisle = classify_aisle(title)
                    cats = [str(first.get("category") or "")]
                    location = _infer_location_from_tags(cats, title, aisle)
                    pantry_cat = classify_pantry_category(title, tags=cats, aisle=aisle)
                    imgs = first.get("images") or []
                    img = str(imgs[0]).strip() if isinstance(imgs, list) and imgs else ""
                    nut = _fetch_usda_nutrition(title) or _lookup_local_nutrition(title) or empty_nutrition()
                    nut.pop("category_hint", None)
                    saved = upsert_cached_barcode(
                        conn,
                        barcode=code,
                        item_name=title,
                        brand=raw_brand,
                        amount=amt,
                        unit=unit,
                        aisle=aisle,
                        category=pantry_cat,
                        location=location,
                        image_url=img,
                        source="upcitemdb",
                        **nut,
                    )
                    return {"found": True, "cached": False, **saved}
    except Exception:
        pass

    return {
        "found": False,
        "cached": False,
        "barcode": code,
        "item_name": "",
        "brand": "",
        "amount": 1.0,
        "unit": "",
        "aisle": "Other",
        "category": "Other",
        "location": "Pantry",
        "image_url": "",
        "source": "not_found",
        **empty_nutrition(),
    }


def extract_barcode_from_photo(
    core_conn: sqlite3.Connection,
    chef_conn: sqlite3.Connection,
    file_bytes: bytes,
) -> Dict[str, Any]:
    """Use local/configured Vision LLM when client-side barcode decoding cannot read a photo."""
    jpeg_bytes = _image_bytes_to_jpeg(file_bytes)
    prompt = (
        "Inspect this grocery product or barcode photo.\n"
        "Read any printed UPC / EAN barcode digits accurately, plus the product name, brand, and package size if visible.\n"
        "Return a valid JSON object with keys:\n"
        '- "barcode": string of 6-14 digits only (or "" if unreadable)\n'
        '- "item_name": concise product name (or "" if not visible)\n'
        '- "brand": brand name (or "")\n'
        '- "quantity": package size like "16 oz" or "500 g" (or "")'
    )
    parsed, model_used = _call_chef_vision_json(core_conn, prompt, jpeg_bytes)
    raw_code = str(parsed.get("barcode") or "").strip()
    vision_name = str(parsed.get("item_name") or "").strip()
    vision_brand = str(parsed.get("brand") or "").strip()
    vision_qty = str(parsed.get("quantity") or "").strip()

    if raw_code:
        try:
            lookup = lookup_barcode_product(chef_conn, raw_code)
            if not lookup["found"] and vision_name:
                amt, unit = parse_product_quantity(vision_qty)
                title = _clean_product_title(vision_name, vision_brand)
                aisle = classify_aisle(title)
                lookup.update(
                    {
                        "item_name": title,
                        "brand": vision_brand,
                        "amount": amt,
                        "unit": unit,
                        "aisle": aisle,
                        "location": infer_pantry_location(title, aisle),
                        "source": f"vision:{model_used}",
                    }
                )
            lookup["model_used"] = model_used
            return lookup
        except ValueError:
            pass

    amt, unit = parse_product_quantity(vision_qty)
    title = _clean_product_title(vision_name, vision_brand)
    aisle = classify_aisle(title) if title else "Other"
    pantry_cat = classify_pantry_category(title, aisle=aisle) if title else "Other"
    return {
        "found": False,
        "cached": False,
        "barcode": "",
        "item_name": title,
        "brand": vision_brand,
        "amount": amt,
        "unit": unit,
        "aisle": aisle,
        "category": pantry_cat,
        "location": infer_pantry_location(title, aisle) if title else "Pantry",
        "image_url": "",
        "source": f"vision:{model_used}",
        "model_used": model_used,
        **empty_nutrition(),
    }
