from __future__ import annotations

import ast
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import inspect
import io
import json
import re
import sqlite3
import sys
import tempfile
from typing import Any, BinaryIO, Dict, List, Optional, Tuple, Union
from urllib.parse import urljoin, urlparse
import zipfile

import requests

from ...core.url_safety import validate_outbound_url
from .ai_chef import _parse_int_opt
from .db import (
    bulk_create_recipes,
    classify_aisle,
    get_chef_settings,
    get_kaggle_credentials,
    parse_step_duration_seconds,
)
from .ingest import _extract_image_url, _flatten_instructions, _parse_iso_minutes, parse_ingredient_line

try:
    csv.field_size_limit(min(sys.maxsize, 10_000_000))
except Exception:
    pass

_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) CredenzaChef/1.0"}
_SAFE_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_GITHUB_URL_RE = re.compile(
    r"^(?:https?://(?:www\.)?github\.com/)?([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:/tree/([A-Za-z0-9_./-]+))?/?$"
)
_KAGGLE_URL_RE = re.compile(
    r"^(?:kaggle:|https?://(?:www\.)?kaggle\.com/datasets/)([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)(?:[/?#].*)?$",
    re.IGNORECASE,
)
_HREF_LINK_RE = re.compile(r'href=["\']([^"\']+)["\']', re.IGNORECASE)

_CACHE_TTL_SECONDS = 1800
_SPOOL_THRESHOLD_BYTES = 32 * 1024 * 1024  # 32 MB RAM threshold -> disk spool
_MAX_DOWNLOAD_BYTES = 500 * 1024 * 1024  # 500 MB cap

_DATASET_CATALOG_CACHE: Dict[str, Dict[str, Any]] = {}


def clear_dataset_import_cache() -> None:
    _DATASET_CATALOG_CACHE.clear()


def parse_github_repo_spec(raw: str) -> Optional[Tuple[str, str, Optional[str]]]:
    cleaned = (raw or "").strip()
    if not cleaned:
        return None
    if cleaned.startswith(("http://", "https://")) and "github.com" not in cleaned.lower():
        return None
    if cleaned.lower().startswith("kaggle:"):
        return None
    m = _GITHUB_URL_RE.match(cleaned.rstrip("/"))
    if not m:
        return None
    owner, repo, branch = m.group(1), m.group(2), m.group(3)
    if not (_SAFE_SLUG_RE.match(owner) and _SAFE_SLUG_RE.match(repo)):
        return None
    if branch:
        branch = branch.strip().strip("/")
        if not all(_SAFE_SLUG_RE.match(seg) for seg in branch.split("/")):
            return None
    return owner, repo, (branch or None)


def parse_kaggle_dataset_spec(raw: str) -> Optional[Tuple[str, str]]:
    cleaned = (raw or "").strip()
    if not cleaned:
        return None
    m = _KAGGLE_URL_RE.match(cleaned)
    if not m:
        return None
    owner, slug = m.group(1).strip(), m.group(2).strip()
    if not (_SAFE_SLUG_RE.match(owner) and _SAFE_SLUG_RE.match(slug)):
        return None
    return owner, slug


def _stream_download(
    url: str,
    *,
    allowed_hosts: Optional[set[str]] = None,
    auth: Optional[Tuple[str, str]] = None,
    timeout: Tuple[int, int] = (15, 180),
) -> Tuple[BinaryIO, str, int]:
    safe_url = validate_outbound_url(url, allowed_hosts=allowed_hosts, allow_subdomains=bool(allowed_hosts))
    resp = requests.get(
        safe_url,
        headers=_HEADERS,
        auth=auth,
        timeout=timeout,
        stream=True,
    )
    if resp.status_code != 200:
        raise ValueError(f"HTTP {resp.status_code} downloading {safe_url}")

    spooled = tempfile.SpooledTemporaryFile(max_size=_SPOOL_THRESHOLD_BYTES)
    total = 0
    try:
        for chunk in resp.iter_content(chunk_size=131072):
            if not chunk:
                continue
            total += len(chunk)
            if total > _MAX_DOWNLOAD_BYTES:
                raise ValueError("Dataset archive exceeds 500 MB safety limit.")
            spooled.write(chunk)
    except Exception:
        spooled.close()
        raise
    spooled.seek(0)
    ctype = (resp.headers.get("Content-Type") or "").lower()
    return spooled, ctype, total


def _peek_stream_bytes(stream: BinaryIO, n: int = 16) -> bytes:
    pos = stream.tell()
    stream.seek(0)
    head = stream.read(n)
    stream.seek(pos)
    return head


def _detect_payload_kind(raw_or_stream: Union[bytes, BinaryIO], hint_url: str = "", ctype: str = "") -> str:
    head = raw_or_stream[:8] if isinstance(raw_or_stream, (bytes, bytearray)) else _peek_stream_bytes(raw_or_stream, 8)
    low_hint = (hint_url or "").split("?", 1)[0].lower()
    if head[:4] == b"PK\x03\x04" or low_hint.endswith(".zip") or "zip" in ctype:
        return "zip"
    if low_hint.endswith(".csv") or "text/csv" in ctype:
        return "csv"
    if low_hint.endswith((".jsonl", ".ndjson")):
        return "jsonl"
    return "json"


def _download_github_zipball(owner: str, repo: str, branch: str = "") -> Tuple[BinaryIO, str]:
    candidates = [branch] if branch else ["master", "main"]
    last_err = ""
    for cand in candidates:
        zip_url = f"https://codeload.github.com/{owner}/{repo}/zip/refs/heads/{cand}"
        try:
            spooled, _, _ = _stream_download(zip_url, allowed_hosts={"codeload.github.com", "github.com"})
            if _peek_stream_bytes(spooled, 4) == b"PK\x03\x04":
                return spooled, cand
            spooled.close()
        except Exception as exc:
            last_err = str(exc)

    api_zip = f"https://api.github.com/repos/{owner}/{repo}/zipball"
    try:
        spooled, _, _ = _stream_download(api_zip, allowed_hosts={"api.github.com", "codeload.github.com", "github.com"})
        if _peek_stream_bytes(spooled, 4) == b"PK\x03\x04":
            return spooled, branch or "default"
        spooled.close()
    except Exception as exc:
        last_err = str(exc)

    raise ValueError(f"Could not download GitHub repository '{owner}/{repo}': {last_err}")


def _download_kaggle_dataset(
    chef_conn: Optional[sqlite3.Connection],
    owner: str,
    slug: str,
) -> Tuple[BinaryIO, str]:
    dl_url = f"https://www.kaggle.com/api/v1/datasets/download/{owner}/{slug}"
    k_user, k_key = get_kaggle_credentials(chef_conn) if chef_conn is not None else ("", "")
    auth = (k_user, k_key) if (k_user and k_key) else None

    try:
        spooled, ctype, _ = _stream_download(
            dl_url,
            allowed_hosts={"kaggle.com", "www.kaggle.com", "storage.googleapis.com"},
            auth=auth,
            timeout=(15, 240),
        )
        head = _peek_stream_bytes(spooled, 16)
        if head.lstrip().startswith(b"<!DOCTYPE") or head.lstrip().startswith(b"<html"):
            spooled.close()
            raise ValueError("HTTP 401/HTML sign-in wall returned by Kaggle.")
        kind = _detect_payload_kind(spooled, hint_url=".zip", ctype=ctype)
        return spooled, kind
    except Exception as exc:
        msg = str(exc)
        if "401" in msg or "403" in msg:
            raise ValueError(
                "Kaggle requires an API token for this dataset. Save your Kaggle Username & Key in the Kaggle API Token panel (from kaggle.com → Settings → Create New API Token), or download the CSV/ZIP on Kaggle and use Upload .json / .csv / .zip."
            ) from exc
        raise ValueError(f"Could not download Kaggle dataset '{owner}/{slug}': {msg}") from exc


def _extract_candidate_links_from_html(html_text: str, base_url: str) -> List[str]:
    links: List[str] = []
    seen: set[str] = set()
    for m in _HREF_LINK_RE.finditer(html_text):
        href = (m.group(1) or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:")):
            continue
        full = urljoin(base_url, href)
        low = full.lower()
        if "/-/blob/" in low:
            full = re.sub(r"/-/blob/", "/-/raw/", full, flags=re.IGNORECASE)
            low = full.lower()
        clean_path = low.split("?", 1)[0]
        if any(clean_path.endswith(ext) for ext in (".json", ".jsonl", ".ndjson", ".csv", ".zip")):
            if full not in seen:
                seen.add(full)
                links.append(full)
    links.sort(key=lambda u: (0 if "recipe" in u.lower() else 1, 0 if u.lower().endswith((".json", ".jsonl", ".csv")) else 1))
    return links


def _fetch_dataset_payload(
    source_input: str,
    branch: str = "",
    chef_conn: Optional[sqlite3.Connection] = None,
) -> Tuple[str, str, str, Union[bytes, BinaryIO], str]:
    clean = (source_input or "").strip()
    if not clean:
        raise ValueError("Repository or dataset URL is required.")

    kg = parse_kaggle_dataset_spec(clean)
    if kg is not None:
        owner, slug = kg
        stream, kind = _download_kaggle_dataset(chef_conn, owner, slug)
        return f"kaggle:{owner}/{slug}", "kaggle", "kaggle", stream, kind

    gh = parse_github_repo_spec(clean)
    if gh is not None:
        owner, repo, url_branch = gh
        use_branch = (branch or url_branch or "").strip()
        stream, used_branch = _download_github_zipball(owner, repo, branch=use_branch)
        return f"{owner}/{repo}", used_branch, "github", stream, "zip"

    if not clean.startswith(("http://", "https://")):
        clean = "https://" + clean

    safe_url = validate_outbound_url(clean)
    parsed = urlparse(safe_url)
    base_no_slash = safe_url.split("?", 1)[0].rstrip("/")
    if base_no_slash.endswith(".git"):
        base_no_slash = base_no_slash[:-4]
    low_path = base_no_slash.lower()

    if any(low_path.endswith(ext) for ext in (".json", ".jsonl", ".ndjson", ".csv", ".zip")):
        stream, ctype, _ = _stream_download(safe_url)
        kind = _detect_payload_kind(stream, low_path, ctype)
        label = parsed.netloc + parsed.path
        return label, branch or "direct", "dataset", stream, kind

    repo_slug = base_no_slash.rsplit("/", 1)[-1] or "recipes"
    cand_branches = [branch.strip()] if branch.strip() else ["master", "main"]

    for cand in cand_branches:
        for fname in ("recipes.json", "recipes.jsonl", f"{repo_slug}.json"):
            raw_url = f"{base_no_slash}/-/raw/{cand}/{fname}"
            try:
                stream, _, _ = _stream_download(raw_url, timeout=(15, 60))
                if _peek_stream_bytes(stream, 4).lstrip()[:1] in (b"[", b"{"):
                    kind = "jsonl" if fname.endswith(".jsonl") else "json"
                    return safe_url, cand, "dataset", stream, kind
                stream.close()
            except Exception:
                continue

    for cand in cand_branches:
        arch_url = f"{base_no_slash}/-/archive/{cand}/{repo_slug}-{cand}.zip"
        try:
            stream, _, _ = _stream_download(arch_url, timeout=(15, 120))
            if _peek_stream_bytes(stream, 4) == b"PK\x03\x04":
                return safe_url, cand, "dataset", stream, "zip"
            stream.close()
        except Exception:
            continue

    raw_stream, ctype, _ = _stream_download(safe_url, timeout=(15, 60))
    head = _peek_stream_bytes(raw_stream, 8).lstrip()
    if head[:1] in (b"[", b"{"):
        return safe_url, branch or "direct", "dataset", raw_stream, "json"
    if head[:4] == b"PK\x03\x04":
        return safe_url, branch or "direct", "dataset", raw_stream, "zip"

    html_text = raw_stream.read(2_000_000).decode("utf-8", errors="ignore")
    raw_stream.close()
    for candidate_link in _extract_candidate_links_from_html(html_text, safe_url):
        try:
            cand_stream, cand_ctype, _ = _stream_download(candidate_link, timeout=(15, 120))
            kind = _detect_payload_kind(cand_stream, candidate_link, cand_ctype)
            if kind in ("zip", "csv") or _peek_stream_bytes(cand_stream, 4).lstrip()[:1] in (b"[", b"{"):
                return safe_url, branch or "linked", "dataset", cand_stream, kind
            cand_stream.close()
        except Exception:
            continue

    raise ValueError(
        f"Could not locate a JSON, CSV, or ZIP recipe dataset at '{safe_url}'. Try pointing directly to a raw file URL or uploading it locally."
    )


def _parse_list_cell(val: Any) -> List[str]:
    if val is None or val == "":
        return []
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    s = str(val).strip()
    if not s:
        return []
    if s.startswith("[") and s.endswith("]"):
        try:
            parsed = json.loads(s)
            if isinstance(parsed, list):
                return [str(x).strip() for x in parsed if str(x).strip()]
        except Exception:
            pass
        try:
            parsed_lit = ast.literal_eval(s)
            if isinstance(parsed_lit, (list, tuple)):
                return [str(x).strip() for x in parsed_lit if str(x).strip()]
        except Exception:
            pass
    if "\n" in s:
        return [ln.strip() for ln in s.splitlines() if ln.strip()]
    if ";" in s:
        return [p.strip() for p in s.split(";") if p.strip()]
    if "|" in s:
        return [p.strip() for p in s.split("|") if p.strip()]
    return [p.strip() for p in s.split(",") if p.strip()]


def _map_course_to_category(raw_course: Any, title: str, tags: List[str]) -> str:
    txt = ""
    if isinstance(raw_course, list) and raw_course:
        txt = str(raw_course[0]).strip()
    elif isinstance(raw_course, str) and raw_course.strip():
        txt = raw_course.strip()
    low = txt.lower()
    if low:
        if any(w in low for w in ("breakfast", "brunch")):
            return "Breakfast"
        if any(w in low for w in ("dessert", "sweet", "cake", "cookie", "pastry", "baking")):
            return "Dessert"
        if any(w in low for w in ("sauce", "condiment", "dip", "dressing", "marinade")):
            return "Sauce"
        if any(w in low for w in ("side", "appetizer", "starter", "snack", "bread")):
            return "Side"
        if any(w in low for w in ("lunch", "salad", "sandwich", "soup")):
            return "Lunch"
        if any(w in low for w in ("main", "dinner", "entree", "entrée")):
            return "Dinner"
        if len(txt) <= 24 and not txt.startswith("["):
            return txt.title()
    return _infer_category(title, tags)


def _infer_category(title: str, tags: List[str]) -> str:
    hay = f"{title} {' '.join(tags)}".lower()
    if any(w in hay for w in ("cake", "cookie", "brownie", "pie", "tart", "pudding", "ice cream", "dessert", "mousse", "cheesecake", "cobbler", "crumble")):
        return "Dessert"
    if any(w in hay for w in ("pancake", "waffle", "omelet", "omelette", "frittata", "granola", "muffin", "breakfast", "brunch", "french toast")):
        return "Breakfast"
    if any(w in hay for w in ("sauce", "pesto", "salsa", "dressing", "vinaigrette", "gravy", "aioli", "marinade")):
        return "Sauce"
    if any(w in hay for w in ("salad", "slaw", "side dish", "roasted potatoes", "garlic bread", "biscuit")):
        return "Side"
    if any(w in hay for w in ("sandwich", "wrap", "panini", "lunch")):
        return "Lunch"
    return "Dinner"


def _is_truthy_flag(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    return str(val or "").strip().lower() in ("1", "true", "yes", "y")


def _build_lightweight_catalog_entry(
    obj: Dict[str, Any],
    *,
    id_key: str,
    fallback_source: str,
    fallback_url: str,
    default_servings: int,
    source_type: str,
) -> Optional[Dict[str, Any]]:
    """Build a low-memory catalog entry; full ingredient/timer parsing runs lazily on import."""
    if not isinstance(obj, dict):
        return None
    low = {str(k).strip().lower(): v for k, v in obj.items() if k is not None}

    title = str(
        low.get("title")
        or low.get("recipe_title")
        or low.get("name")
        or low.get("dish_name")
        or low.get("recipe_name")
        or ""
    ).strip()
    if not title or len(title) < 2:
        return None

    raw_ings_val = (
        low.get("ingredients")
        or low.get("cleaned_ingredients")
        or low.get("recipe_ingredients")
        or low.get("recipeingredient")
        or low.get("ingredient_list")
        or low.get("ner")
    )
    if isinstance(raw_ings_val, list):
        ing_items = raw_ings_val
    else:
        ing_items = _parse_list_cell(raw_ings_val)
    if not ing_items:
        return None

    raw_steps_val = (
        low.get("directions")
        or low.get("method")
        or low.get("steps")
        or low.get("instructions")
        or low.get("recipe_instructions")
        or low.get("recipeinstructions")
    )
    if isinstance(raw_steps_val, list):
        step_items = raw_steps_val
    else:
        step_items = _parse_list_cell(raw_steps_val)
    if not step_items:
        return None

    rec_url = str(low.get("url") or low.get("link") or fallback_url or "").strip()
    source_domain = str(low.get("source") or "").strip()
    if not source_domain and rec_url.startswith(("http://", "https://")):
        host = (urlparse(rec_url).hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        source_domain = host
    author = str(low.get("author") or "").strip()
    if not source_domain:
        source_domain = author or fallback_source

    language = str(low.get("language") or "en").strip() or "en"
    description = str(low.get("description") or "").strip()[:500]

    cuisine_vals = _parse_list_cell(
        low.get("cuisine")
        or low.get("cuisines")
        or low.get("cuisine_list")
        or low.get("recipecuisine")
        or low.get("region")
    )
    cuisine = cuisine_vals[0] if cuisine_vals else ""

    tags: List[str] = []
    seen_tags: set[str] = set()

    def _add_tag(t: str) -> None:
        clean_t = t.strip()
        if clean_t and clean_t.lower() not in seen_tags:
            seen_tags.add(clean_t.lower())
            tags.append(clean_t)

    for col in ("tags", "keywords", "subcategory", "taste", "taste_profile", "flavor_profile", "difficulty", "complexity", "diet", "dietary_tags"):
        for val in _parse_list_cell(low.get(col)):
            if val.lower() not in ("none", "nan", "null", "unknown"):
                _add_tag(val)
    for flag_col, label in (
        ("is_vegan", "vegan"),
        ("is_vegetarian", "vegetarian"),
        ("is_gluten_free", "gluten-free"),
        ("is_halal", "halal"),
        ("is_dairy_free", "dairy-free"),
    ):
        if _is_truthy_flag(low.get(flag_col)):
            _add_tag(label)
    if author:
        _add_tag(author)

    category = _map_course_to_category(
        low.get("course") or low.get("courses") or low.get("category") or low.get("recipecategory") or low.get("meal_type"),
        title,
        tags,
    )

    prep_m = (
        _parse_int_opt(low.get("prep_minutes"))
        or _parse_int_opt(low.get("prep_time"))
        or _parse_int_opt(low.get("est_prep_time"))
        or _parse_int_opt(low.get("est_prep_time_min"))
        or _parse_iso_minutes(low.get("preptime"))
    )
    cook_m = (
        _parse_int_opt(low.get("cook_minutes"))
        or _parse_int_opt(low.get("cook_time"))
        or _parse_int_opt(low.get("est_cook_time"))
        or _parse_int_opt(low.get("est_cook_time_min"))
        or _parse_iso_minutes(low.get("cooktime"))
    )
    total_m = _parse_int_opt(low.get("total_time") or low.get("estimated_time"))
    if cook_m is None and total_m is not None:
        cook_m = max(0, total_m - (prep_m or 0))

    prep_final = max(0, prep_m if prep_m is not None else 15)
    cook_final = max(0, cook_m if cook_m is not None else 25)
    servings = _parse_int_opt(low.get("servings") or low.get("recipeyield")) or default_servings

    nut = low.get("nutrition") if isinstance(low.get("nutrition"), dict) else {}
    calories = _parse_int_opt(low.get("calories") or nut.get("calories"))
    protein_g = _parse_int_opt(low.get("protein_g") or nut.get("proteinContent"))
    carbs_g = _parse_int_opt(low.get("carbs_g") or nut.get("carbohydrateContent"))
    fat_g = _parse_int_opt(low.get("fat_g") or nut.get("fatContent"))
    image_url = _extract_image_url(low.get("image") or low.get("image_url"))

    ing_preview_txt = " ".join(
        str(x.get("item") or x.get("name") or x) if isinstance(x, dict) else str(x)
        for x in ing_items[:18]
    )

    return {
        "id_key": id_key,
        "title": title,
        "source": source_domain,
        "author": author,
        "language": language,
        "category": category,
        "cuisine": cuisine,
        "tags": tags[:12],
        "ingredient_count": len(ing_items),
        "step_count": len(step_items),
        "total_minutes": prep_final + cook_final,
        "source_url": rec_url,
        "_search_blob": f"{title} {source_domain} {author} {cuisine} {description} {' '.join(tags)} {ing_preview_txt}".lower(),
        "_raw": {
            "title": title,
            "source_domain": source_domain,
            "author": author,
            "description": description,
            "cuisine": cuisine,
            "category": category,
            "servings": max(1, min(48, servings)),
            "prep_minutes": prep_final,
            "cook_minutes": cook_m,
            "ingredients": ing_items,
            "steps": step_items,
            "tags": tags[:12],
            "calories": calories,
            "protein_g": protein_g,
            "carbs_g": carbs_g,
            "fat_g": fat_g,
            "source_type": source_type,
            "source_url": rec_url,
            "image_url": image_url,
        },
    }


def _materialize_recipe_draft(entry: Dict[str, Any]) -> Dict[str, Any]:
    raw = entry["_raw"]
    ingredients: List[Dict[str, Any]] = []
    for item in raw["ingredients"]:
        if isinstance(item, str) and item.strip():
            ingredients.append(parse_ingredient_line(item))
        elif isinstance(item, dict) and (item.get("item") or item.get("name")):
            nm = str(item.get("item") or item.get("name")).strip()
            ingredients.append(
                {
                    "amount": float(item["amount"]) if item.get("amount") is not None else None,
                    "unit": str(item.get("unit") or "").strip(),
                    "item": nm,
                    "prep": str(item.get("prep") or "").strip(),
                    "aisle": classify_aisle(nm, str(item.get("aisle") or "Other")),
                    "optional": bool(item.get("optional", False)),
                }
            )

    steps: List[Dict[str, Any]] = []
    for st in raw["steps"]:
        if isinstance(st, str) and st.strip():
            inst = st.strip()
            steps.append(
                {
                    "step_num": len(steps) + 1,
                    "instruction": inst,
                    "duration_sec": parse_step_duration_seconds(inst),
                    "tip": "",
                }
            )
        elif isinstance(st, dict):
            inst = str(st.get("instruction") or st.get("text") or st.get("name") or "").strip()
            if inst:
                dur = _parse_int_opt(st.get("duration_sec"))
                if dur is None:
                    dur = parse_step_duration_seconds(inst)
                steps.append(
                    {
                        "step_num": len(steps) + 1,
                        "instruction": inst,
                        "duration_sec": dur,
                        "tip": str(st.get("tip") or "").strip(),
                    }
                )

    cook_m = raw["cook_minutes"]
    if cook_m is None:
        total_sec = sum(int(st.get("duration_sec") or 0) for st in steps if st.get("duration_sec"))
        cook_m = max(10, min(240, int(round(total_sec / 60)))) if total_sec > 0 else 25

    author = raw["author"]
    source_domain = raw["source_domain"]
    subtitle_parts = [p for p in (source_domain, f"by {author}" if author and author != source_domain else "") if p]

    return {
        "title": raw["title"],
        "subtitle": " · ".join(subtitle_parts),
        "description": raw["description"],
        "cuisine": raw["cuisine"],
        "category": raw["category"],
        "servings": raw["servings"],
        "prep_minutes": raw["prep_minutes"],
        "cook_minutes": cook_m,
        "ingredients": ingredients,
        "steps": steps,
        "tags": raw["tags"],
        "equipment": [],
        "calories": raw["calories"],
        "protein_g": raw["protein_g"],
        "carbs_g": raw["carbs_g"],
        "fat_g": raw["fat_g"],
        "source_type": raw["source_type"],
        "source_url": raw["source_url"],
        "image_url": raw["image_url"],
        "notes": f"Author: {author}" if author else "",
        "_pre_normalized": True,
    }


def _parse_markdown_recipe(
    md_text: str,
    *,
    id_key: str,
    rel_path: str,
    fallback_source: str,
    blob_url: str,
    default_servings: int,
    source_type: str,
) -> Optional[Dict[str, Any]]:
    base_name = rel_path.rsplit("/", 1)[-1].lower()
    if base_name in ("readme.md", "license.md", "contributing.md", "changelog.md"):
        return None
    lines = md_text.splitlines()
    title = ""
    section = ""
    ing_lines: List[str] = []
    step_lines: List[str] = []

    for raw in lines:
        s = raw.strip()
        if not s:
            continue
        if s.startswith("# ") and not title:
            title = s[2:].strip()
            continue
        m_h = re.match(r"^#{2,3}\s+(.+)$", s)
        if m_h:
            hdr = m_h.group(1).strip().lower()
            if "ingredient" in hdr:
                section = "ingredients"
            elif any(w in hdr for w in ("direction", "instruction", "method", "steps", "preparation")):
                section = "steps"
            else:
                section = ""
            continue
        if section == "ingredients":
            cleaned = re.sub(r"^(?:[-*+]|\d+[.)])\s+", "", s).strip()
            if cleaned:
                ing_lines.append(cleaned)
        elif section == "steps":
            cleaned = re.sub(r"^(?:[-*+]|\d+[.)])\s+", "", s).strip()
            if cleaned:
                step_lines.append(cleaned)

    if not title or not ing_lines or not step_lines:
        return None

    return _build_lightweight_catalog_entry(
        {
            "title": title,
            "ingredients": ing_lines,
            "directions": step_lines,
            "url": blob_url,
            "source": fallback_source,
        },
        id_key=id_key,
        fallback_source=fallback_source,
        fallback_url=blob_url,
        default_servings=default_servings,
        source_type=source_type,
    )


def _extract_list_from_parsed_json(parsed: Any) -> List[Dict[str, Any]]:
    if isinstance(parsed, list):
        return [x for x in parsed if isinstance(x, dict)]
    if isinstance(parsed, dict):
        if any(k in parsed for k in ("ingredients", "Ingredients", "recipeIngredient")):
            return [parsed]
        for key in ("recipes", "data", "items", "results"):
            sub = parsed.get(key)
            if isinstance(sub, list):
                return [x for x in sub if isinstance(x, dict)]
        vals = [v for v in parsed.values() if isinstance(v, dict)]
        if vals and any(any(k in v for k in ("ingredients", "Ingredients", "title", "name", "Name")) for v in vals[:5]):
            return vals
    return []


def _parse_text_stream_into_catalog(
    text_stream: io.TextIOBase,
    ext: str,
    *,
    rel_prefix: str,
    fallback_source: str,
    blob_url: str,
    default_servings: int,
    source_type: str,
    add_entry: Any,
) -> None:
    if ext == "csv":
        try:
            reader = csv.DictReader(text_stream)
            for idx, row in enumerate(reader):
                if isinstance(row, dict):
                    add_entry(
                        _build_lightweight_catalog_entry(
                            row,
                            id_key=f"{rel_prefix}#{idx}",
                            fallback_source=fallback_source,
                            fallback_url=blob_url,
                            default_servings=default_servings,
                            source_type=source_type,
                        )
                    )
        except Exception:
            pass
        return

    text = text_stream.read()
    objs: List[Dict[str, Any]] = []
    if ext == "json":
        try:
            parsed = json.loads(text)
            objs = _extract_list_from_parsed_json(parsed)
        except Exception:
            objs = []

    if not objs:
        for line in text.splitlines():
            ls = line.strip()
            if ls.startswith("{"):
                try:
                    row_obj = json.loads(ls)
                    if isinstance(row_obj, dict):
                        objs.append(row_obj)
                except Exception:
                    continue

    single = len(objs) == 1
    for idx, obj in enumerate(objs):
        rec_key = rel_prefix if single else f"{rel_prefix}#{idx}"
        add_entry(
            _build_lightweight_catalog_entry(
                obj,
                id_key=rec_key,
                fallback_source=fallback_source,
                fallback_url=blob_url,
                default_servings=default_servings,
                source_type=source_type,
            )
        )


def parse_dataset_bytes(
    payload: Union[bytes, BinaryIO],
    content_kind: str,
    *,
    source_label: str,
    branch: str,
    default_servings: int,
    source_type: str,
) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()
    seen_titles: set[str] = set()

    def _add_entry(rec: Optional[Dict[str, Any]]) -> None:
        if rec is None:
            return
        k = rec["id_key"]
        t_low = rec["title"].strip().lower()
        if k in seen_ids or t_low in seen_titles:
            return
        seen_ids.add(k)
        seen_titles.add(t_low)
        entries.append(rec)

    stream: BinaryIO = io.BytesIO(payload) if isinstance(payload, (bytes, bytearray)) else payload
    stream.seek(0)
    gh_info = parse_github_repo_spec(source_label)

    if content_kind == "zip":
        try:
            zf = zipfile.ZipFile(stream)
        except zipfile.BadZipFile as exc:
            raise ValueError(f"Downloaded ZIP archive is corrupted: {exc}") from exc

        with zf:
            names = [n for n in zf.namelist() if not n.endswith("/")]
            # Process structured JSON/CSV files before Markdown to avoid index TOC noise
            names.sort(key=lambda n: 1 if n.lower().endswith(".md") else 0)

            for member in names:
                rel_path = member.split("/", 1)[1] if "/" in member else member
                low_rel = rel_path.lower()
                if not low_rel.endswith((".json", ".jsonl", ".ndjson", ".csv", ".md")):
                    continue

                blob_url = (
                    f"https://github.com/{gh_info[0]}/{gh_info[1]}/blob/{branch}/{rel_path}"
                    if gh_info is not None
                    else ""
                )

                try:
                    with zf.open(member) as raw_m:
                        wrapper = io.TextIOWrapper(raw_m, encoding="utf-8", errors="ignore", newline="")
                        if low_rel.endswith(".md"):
                            _add_entry(
                                _parse_markdown_recipe(
                                    wrapper.read(),
                                    id_key=rel_path,
                                    rel_path=rel_path,
                                    fallback_source=source_label,
                                    blob_url=blob_url,
                                    default_servings=default_servings,
                                    source_type=source_type,
                                )
                            )
                        else:
                            ext = "csv" if low_rel.endswith(".csv") else ("jsonl" if low_rel.endswith((".jsonl", ".ndjson")) else "json")
                            _parse_text_stream_into_catalog(
                                wrapper,
                                ext,
                                rel_prefix=rel_path,
                                fallback_source=source_label,
                                blob_url=blob_url,
                                default_servings=default_servings,
                                source_type=source_type,
                                add_entry=_add_entry,
                            )
                except Exception:
                    continue
        return entries

    # Single CSV / JSON / JSONL stream
    wrapper = io.TextIOWrapper(stream, encoding="utf-8", errors="ignore", newline="")
    try:
        _parse_text_stream_into_catalog(
            wrapper,
            content_kind,
            rel_prefix="item",
            fallback_source=source_label,
            blob_url="",
            default_servings=default_servings,
            source_type=source_type,
            add_entry=_add_entry,
        )
    finally:
        wrapper.detach()
    return entries


def _call_fetch_dataset_compat(
    source: str,
    branch: str,
    chef_conn: sqlite3.Connection,
) -> Tuple[str, str, str, Union[bytes, BinaryIO], str]:
    try:
        sig = inspect.signature(_fetch_dataset_payload)
        accepts_conn = "chef_conn" in sig.parameters
    except (TypeError, ValueError):
        accepts_conn = False
    if accepts_conn:
        return _fetch_dataset_payload(source, branch=branch, chef_conn=chef_conn)
    return _fetch_dataset_payload(source, branch=branch)


def _load_or_fetch_catalog(
    chef_conn: sqlite3.Connection,
    source: str,
    branch: str = "",
) -> Tuple[str, str, List[Dict[str, Any]]]:
    clean = (source or "").strip()
    cache_key = f"{clean.lower()}|{(branch or '').strip().lower()}"
    now = datetime.now(timezone.utc)
    cached = _DATASET_CATALOG_CACHE.get(cache_key)
    if cached is None and clean.startswith("upload:"):
        cached = _DATASET_CATALOG_CACHE.get(f"{clean.lower()}|")
    if cached is not None:
        age = (now - cached["ts"]).total_seconds()
        if age < _CACHE_TTL_SECONDS:
            return cached["label"], cached["branch"], cached["entries"]

    if clean.startswith("upload:"):
        raise ValueError("Uploaded dataset session expired. Please upload the file again.")

    settings = get_chef_settings(chef_conn)
    label, used_branch, src_type, payload_obj, kind = _call_fetch_dataset_compat(clean, branch, chef_conn)
    try:
        entries = parse_dataset_bytes(
            payload_obj,
            kind,
            source_label=label,
            branch=used_branch,
            default_servings=settings["default_servings"],
            source_type=src_type,
        )
    finally:
        if not isinstance(payload_obj, (bytes, bytearray)) and hasattr(payload_obj, "close"):
            try:
                payload_obj.close()
            except Exception:
                pass

    if not entries:
        raise ValueError(f"No recipes matching known schemas were found in '{label}'.")

    _DATASET_CATALOG_CACHE[cache_key] = {
        "ts": now,
        "label": label,
        "branch": used_branch,
        "entries": entries,
    }
    return label, used_branch, entries


def _filter_catalog_entries(
    entries: List[Dict[str, Any]],
    *,
    query: str = "",
    tag: str = "",
    source_filter: str = "",
    language: str = "",
    category: str = "",
    cuisine: str = "",
) -> List[Dict[str, Any]]:
    ql = (query or "").strip().lower()
    tl = (tag or "").strip().lower()
    sl = (source_filter or "").strip().lower()
    ll = (language or "").strip().lower()
    cl = (category or "").strip().lower()
    cul = (cuisine or "").strip().lower()

    out: List[Dict[str, Any]] = []
    for e in entries:
        if ll and ll != "all" and not e["language"].lower().startswith(ll):
            continue
        if sl and sl != "all" and e["source"].lower() != sl:
            continue
        if cl and cl != "all" and e["category"].lower() != cl:
            continue
        if cul and cul != "all" and (e.get("cuisine") or "").lower() != cul:
            continue
        if tl and tl != "all" and not any(t.lower() == tl for t in e["tags"]):
            continue
        if ql and ql not in e["_search_blob"]:
            continue
        out.append(e)
    return out


def _get_existing_vault_keys(chef_conn: sqlite3.Connection) -> Tuple[set[str], set[str]]:
    existing_titles = {
        str(r["t"])
        for r in chef_conn.execute("SELECT LOWER(TRIM(title)) AS t FROM chef_recipes").fetchall()
        if r["t"]
    }
    existing_urls = {
        str(r["source_url"]).strip().lower()
        for r in chef_conn.execute("SELECT source_url FROM chef_recipes WHERE source_url != ''").fetchall()
        if r["source_url"]
    }
    return existing_titles, existing_urls


def _is_entry_in_vault(entry: Dict[str, Any], existing_titles: set[str], existing_urls: set[str]) -> bool:
    t_low = entry["title"].strip().lower()
    u_low = (entry.get("source_url") or "").strip().lower()
    return bool(t_low in existing_titles or (u_low and u_low in existing_urls))


def _build_preview_payload(
    chef_conn: sqlite3.Connection,
    *,
    source_key: str,
    label: str,
    branch: str,
    entries: List[Dict[str, Any]],
    query: str = "",
    tag: str = "",
    source_filter: str = "",
    language: str = "",
    category: str = "",
    cuisine: str = "",
    hide_in_vault: bool = True,
    limit: int = 60,
    offset: int = 0,
) -> Dict[str, Any]:
    lang_counts = Counter(e["language"] for e in entries if e["language"])
    src_counts = Counter(e["source"] for e in entries if e["source"])
    cat_counts = Counter(e["category"] for e in entries if e["category"])
    cuis_counts = Counter(e["cuisine"] for e in entries if e.get("cuisine"))
    tag_counts: Counter[str] = Counter()
    for e in entries:
        for t in e["tags"]:
            tag_counts[t] += 1

    filtered = _filter_catalog_entries(
        entries,
        query=query,
        tag=tag,
        source_filter=source_filter,
        language=language,
        category=category,
        cuisine=cuisine,
    )

    existing_titles, existing_urls = _get_existing_vault_keys(chef_conn)
    already_in_vault_count = 0
    if hide_in_vault:
        display_pool: List[Dict[str, Any]] = []
        for e in filtered:
            if _is_entry_in_vault(e, existing_titles, existing_urls):
                already_in_vault_count += 1
            else:
                display_pool.append(e)
    else:
        for e in filtered:
            if _is_entry_in_vault(e, existing_titles, existing_urls):
                already_in_vault_count += 1
        display_pool = filtered
    remaining_count = len(filtered) - already_in_vault_count

    safe_offset = max(0, int(offset))
    safe_limit = max(1, min(200, int(limit)))
    page = display_pool[safe_offset : safe_offset + safe_limit]

    items = []
    for e in page:
        in_vault = False if hide_in_vault else _is_entry_in_vault(e, existing_titles, existing_urls)
        items.append(
            {
                "id_key": e["id_key"],
                "title": e["title"],
                "source": e["source"],
                "author": e["author"],
                "language": e["language"],
                "category": e["category"],
                "cuisine": e.get("cuisine") or "",
                "tags": e["tags"],
                "ingredient_count": e["ingredient_count"],
                "step_count": e["step_count"],
                "total_minutes": e["total_minutes"],
                "source_url": e["source_url"],
                "already_in_vault": in_vault,
            }
        )

    return {
        "source_key": source_key,
        "source_label": label,
        "branch": branch,
        "total_in_dataset": len(entries),
        "filtered_count": len(filtered),
        "already_in_vault_count": already_in_vault_count,
        "remaining_count": remaining_count,
        "hide_in_vault": bool(hide_in_vault),
        "languages": [{"value": k, "count": v} for k, v in lang_counts.most_common(20)],
        "top_sources": [{"value": k, "count": v} for k, v in src_counts.most_common(25)],
        "categories": [{"value": k, "count": v} for k, v in cat_counts.most_common(12)],
        "top_cuisines": [{"value": k, "count": v} for k, v in cuis_counts.most_common(25)],
        "top_tags": [{"value": k, "count": v} for k, v in tag_counts.most_common(30)],
        "items": items,
    }


def preview_dataset_source(
    chef_conn: sqlite3.Connection,
    *,
    source: str,
    branch: str = "",
    query: str = "",
    tag: str = "",
    source_filter: str = "",
    language: str = "",
    category: str = "",
    cuisine: str = "",
    hide_in_vault: bool = True,
    limit: int = 60,
    offset: int = 0,
) -> Dict[str, Any]:
    label, used_branch, entries = _load_or_fetch_catalog(chef_conn, source, branch=branch)
    return _build_preview_payload(
        chef_conn,
        source_key=source.strip(),
        label=label,
        branch=used_branch,
        entries=entries,
        query=query,
        tag=tag,
        source_filter=source_filter,
        language=language,
        category=category,
        cuisine=cuisine,
        hide_in_vault=hide_in_vault,
        limit=limit,
        offset=offset,
    )


def preview_uploaded_dataset(
    chef_conn: sqlite3.Connection,
    *,
    filename: str,
    raw_bytes: Union[bytes, BinaryIO],
    hide_in_vault: bool = True,
    limit: int = 60,
) -> Dict[str, Any]:
    if isinstance(raw_bytes, (bytes, bytearray)):
        if not raw_bytes:
            raise ValueError("Uploaded dataset file is empty.")
        if len(raw_bytes) > _MAX_DOWNLOAD_BYTES:
            raise ValueError("Uploaded dataset file exceeds 500 MB limit.")
        hasher = hashlib.sha256(raw_bytes)
    else:
        raw_bytes.seek(0, io.SEEK_END)
        sz = raw_bytes.tell()
        if sz == 0:
            raise ValueError("Uploaded dataset file is empty.")
        if sz > _MAX_DOWNLOAD_BYTES:
            raise ValueError("Uploaded dataset file exceeds 500 MB limit.")
        raw_bytes.seek(0)
        hasher = hashlib.sha256()
        while True:
            chunk = raw_bytes.read(1048576)
            if not chunk:
                break
            hasher.update(chunk)
        raw_bytes.seek(0)

    settings = get_chef_settings(chef_conn)
    kind = _detect_payload_kind(raw_bytes, filename)
    clean_name = (filename or "uploaded_dataset.json").strip()
    entries = parse_dataset_bytes(
        raw_bytes,
        kind,
        source_label=clean_name,
        branch="upload",
        default_servings=settings["default_servings"],
        source_type="dataset",
    )
    if not entries:
        raise ValueError(f"No valid recipes were found in uploaded file '{clean_name}'.")

    digest = hasher.hexdigest()[:12]
    source_key = f"upload:{digest}"
    _DATASET_CATALOG_CACHE[f"{source_key}|"] = {
        "ts": datetime.now(timezone.utc),
        "label": clean_name,
        "branch": "upload",
        "entries": entries,
    }

    return _build_preview_payload(
        chef_conn,
        source_key=source_key,
        label=clean_name,
        branch="upload",
        entries=entries,
        hide_in_vault=hide_in_vault,
        limit=limit,
    )


def import_dataset_source(
    chef_conn: sqlite3.Connection,
    *,
    source: str,
    branch: str = "",
    id_keys: Optional[List[str]] = None,
    query: str = "",
    tag: str = "",
    source_filter: str = "",
    language: str = "",
    category: str = "",
    cuisine: str = "",
    limit: int = 100,
    skip_duplicates: bool = True,
) -> Dict[str, Any]:
    label, used_branch, entries = _load_or_fetch_catalog(chef_conn, source, branch=branch)
    pre_skipped = 0
    if id_keys:
        wanted = set(id_keys)
        selected = [e for e in entries if e["id_key"] in wanted]
        drafts = [_materialize_recipe_draft(e) for e in selected]
        res = bulk_create_recipes(
            chef_conn,
            drafts,
            skip_duplicates=skip_duplicates,
        )
    else:
        filtered = _filter_catalog_entries(
            entries,
            query=query,
            tag=tag,
            source_filter=source_filter,
            language=language,
            category=category,
            cuisine=cuisine,
        )
        max_limit = 100_000 if int(limit) <= 0 else min(100_000, int(limit))
        if skip_duplicates:
            existing_titles, existing_urls = _get_existing_vault_keys(chef_conn)
            seen_titles = set(existing_titles)
            seen_urls = set(existing_urls)
            selected = []
            for e in filtered:
                t_low = e["title"].strip().lower()
                u_low = (e.get("source_url") or "").strip().lower()
                if t_low in seen_titles or (u_low and u_low in seen_urls):
                    pre_skipped += 1
                    continue
                seen_titles.add(t_low)
                if u_low:
                    seen_urls.add(u_low)
                selected.append(e)
                if len(selected) >= max_limit:
                    break
            drafts = [_materialize_recipe_draft(e) for e in selected]
            res = bulk_create_recipes(
                chef_conn,
                drafts,
                skip_duplicates=False,
            )
        else:
            selected = filtered[:max_limit]
            drafts = [_materialize_recipe_draft(e) for e in selected]
            res = bulk_create_recipes(
                chef_conn,
                drafts,
                skip_duplicates=False,
            )

    return {
        "source_label": label,
        "branch": used_branch,
        "total_matched": len(selected),
        "imported_count": res["imported_count"],
        "skipped_duplicates": pre_skipped + res["skipped_duplicates"],
        "sample_titles": res["sample_titles"],
    }
