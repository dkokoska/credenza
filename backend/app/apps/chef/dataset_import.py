from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import io
import json
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse
import zipfile

import requests

from ...core.url_safety import validate_outbound_url
from .ai_chef import _parse_int_opt
from .db import (
    bulk_create_recipes,
    classify_aisle,
    get_chef_settings,
    parse_step_duration_seconds,
)
from .ingest import _extract_image_url, _flatten_instructions, _parse_iso_minutes, parse_ingredient_line

_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) CredenzaChef/1.0"}
_SAFE_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_GITHUB_URL_RE = re.compile(
    r"^(?:https?://(?:www\.)?github\.com/)?([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:/tree/([A-Za-z0-9_./-]+))?/?$"
)
_HREF_LINK_RE = re.compile(r'href=["\']([^"\']+)["\']', re.IGNORECASE)

_CACHE_TTL_SECONDS = 1800
_MAX_DOWNLOAD_BYTES = 65 * 1024 * 1024  # 65 MB cap

_DATASET_CATALOG_CACHE: Dict[str, Dict[str, Any]] = {}


def clear_dataset_import_cache() -> None:
    _DATASET_CATALOG_CACHE.clear()


def parse_github_repo_spec(raw: str) -> Optional[Tuple[str, str, Optional[str]]]:
    cleaned = (raw or "").strip()
    if not cleaned:
        return None
    if cleaned.startswith(("http://", "https://")) and "github.com" not in cleaned.lower():
        return None
    # Strip trailing slashes before regex check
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


def _stream_download(url: str, *, allowed_hosts: Optional[set[str]] = None, timeout: int = 45) -> Tuple[bytes, str]:
    safe_url = validate_outbound_url(url, allowed_hosts=allowed_hosts, allow_subdomains=bool(allowed_hosts))
    resp = requests.get(safe_url, headers=_HEADERS, timeout=timeout, stream=True)
    if resp.status_code != 200:
        raise ValueError(f"HTTP {resp.status_code} downloading {safe_url}")
    chunks: List[bytes] = []
    total = 0
    for chunk in resp.iter_content(chunk_size=65536):
        if not chunk:
            continue
        total += len(chunk)
        if total > _MAX_DOWNLOAD_BYTES:
            raise ValueError("Dataset archive exceeds 65 MB safety limit.")
        chunks.append(chunk)
    ctype = (resp.headers.get("Content-Type") or "").lower()
    return b"".join(chunks), ctype


def _detect_payload_kind(raw: bytes, hint_url: str = "", ctype: str = "") -> str:
    if raw[:4] == b"PK\x03\x04" or hint_url.lower().endswith(".zip") or "zip" in ctype:
        return "zip"
    if hint_url.lower().endswith((".jsonl", ".ndjson")):
        return "jsonl"
    return "json"


def _download_github_zipball(owner: str, repo: str, branch: str = "") -> Tuple[bytes, str]:
    candidates = [branch] if branch else ["master", "main"]
    last_err = ""
    for cand in candidates:
        zip_url = f"https://codeload.github.com/{owner}/{repo}/zip/refs/heads/{cand}"
        try:
            raw, _ = _stream_download(zip_url, allowed_hosts={"codeload.github.com", "github.com"})
            if raw[:4] == b"PK\x03\x04":
                return raw, cand
        except Exception as exc:
            last_err = str(exc)

    api_zip = f"https://api.github.com/repos/{owner}/{repo}/zipball"
    try:
        raw, _ = _stream_download(api_zip, allowed_hosts={"api.github.com", "codeload.github.com", "github.com"})
        if raw[:4] == b"PK\x03\x04":
            return raw, branch or "default"
    except Exception as exc:
        last_err = str(exc)

    raise ValueError(f"Could not download GitHub repository '{owner}/{repo}': {last_err}")


def _extract_candidate_links_from_html(html_text: str, base_url: str) -> List[str]:
    links: List[str] = []
    seen: set[str] = set()
    for m in _HREF_LINK_RE.finditer(html_text):
        href = (m.group(1) or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:")):
            continue
        full = urljoin(base_url, href)
        low = full.lower()
        # Convert GitLab /-/blob/ to /-/raw/
        if "/-/blob/" in low:
            full = re.sub(r"/-/blob/", "/-/raw/", full, flags=re.IGNORECASE)
            low = full.lower()
        clean_path = low.split("?", 1)[0]
        if any(clean_path.endswith(ext) for ext in (".json", ".jsonl", ".ndjson", ".zip")):
            # Prefer recipes.json or archive zips over misc config json
            if full not in seen:
                seen.add(full)
                links.append(full)
    # Prioritize links containing 'recipe' first
    links.sort(key=lambda u: (0 if "recipe" in u.lower() else 1, 0 if u.lower().endswith((".json", ".jsonl")) else 1))
    return links


def _fetch_dataset_payload(source_input: str, branch: str = "") -> Tuple[str, str, str, bytes, str]:
    """
    Resolve and download dataset bytes from:
    - GitHub repo ('dpapathanasiou/recipes' or full GitHub URL),
    - Direct JSON/JSONL/ZIP URL, or
    - GitLab / institutional repo page (e.g. 'https://frosch.cosy.sbg.ac.at/datasets/json/recipes').
    Returns (source_label, branch_used, source_type, payload_bytes, content_kind).
    """
    clean = (source_input or "").strip()
    if not clean:
        raise ValueError("Repository or dataset URL is required.")

    gh = parse_github_repo_spec(clean)
    if gh is not None:
        owner, repo, url_branch = gh
        use_branch = (branch or url_branch or "").strip()
        raw, used_branch = _download_github_zipball(owner, repo, branch=use_branch)
        return f"{owner}/{repo}", used_branch, "github", raw, "zip"

    if not clean.startswith(("http://", "https://")):
        clean = "https://" + clean

    safe_url = validate_outbound_url(clean)
    parsed = urlparse(safe_url)
    base_no_slash = safe_url.split("?", 1)[0].rstrip("/")
    if base_no_slash.endswith(".git"):
        base_no_slash = base_no_slash[:-4]
    low_path = base_no_slash.lower()

    # Direct file URL (.json, .jsonl, .zip)
    if any(low_path.endswith(ext) for ext in (".json", ".jsonl", ".ndjson", ".zip")):
        raw, ctype = _stream_download(safe_url)
        kind = _detect_payload_kind(raw, low_path, ctype)
        label = parsed.netloc + parsed.path
        return label, branch or "direct", "dataset", raw, kind

    # GitLab archive/raw conventions + HTML page discovery (handles frosch.cosy.sbg.ac.at cleanly)
    repo_slug = base_no_slash.rsplit("/", 1)[-1] or "recipes"
    cand_branches = [branch.strip()] if branch.strip() else ["master", "main"]

    # 1. Try raw JSON filenames commonly hosted in recipe datasets
    for cand in cand_branches:
        for fname in ("recipes.json", "recipes.jsonl", f"{repo_slug}.json"):
            raw_url = f"{base_no_slash}/-/raw/{cand}/{fname}"
            try:
                raw, ctype = _stream_download(raw_url, timeout=30)
                if raw.lstrip()[:1] in (b"[", b"{"):
                    kind = "jsonl" if fname.endswith(".jsonl") else "json"
                    return safe_url, cand, "dataset", raw, kind
            except Exception:
                continue

    # 2. Try GitLab zip archive download
    for cand in cand_branches:
        arch_url = f"{base_no_slash}/-/archive/{cand}/{repo_slug}-{cand}.zip"
        try:
            raw, _ = _stream_download(arch_url, timeout=45)
            if raw[:4] == b"PK\x03\x04":
                return safe_url, cand, "dataset", raw, "zip"
        except Exception:
            continue

    # 3. Fetch HTML page itself: scan links or check if endpoint returned JSON directly
    raw_page, ctype = _stream_download(safe_url, timeout=30)
    stripped_head = raw_page.lstrip()[:1]
    if stripped_head in (b"[", b"{"):
        return safe_url, branch or "direct", "dataset", raw_page, "json"
    if raw_page[:4] == b"PK\x03\x04":
        return safe_url, branch or "direct", "dataset", raw_page, "zip"

    html_text = raw_page.decode("utf-8", errors="ignore")
    for candidate_link in _extract_candidate_links_from_html(html_text, safe_url):
        try:
            cand_raw, cand_ctype = _stream_download(candidate_link, timeout=45)
            kind = _detect_payload_kind(cand_raw, candidate_link, cand_ctype)
            if kind == "zip" or cand_raw.lstrip()[:1] in (b"[", b"{"):
                return safe_url, branch or "linked", "dataset", cand_raw, kind
        except Exception:
            continue

    raise ValueError(
        f"Could not locate a JSON or ZIP recipe dataset at '{safe_url}'. Try pointing directly to a raw .json/.zip link or uploading the file."
    )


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


def _estimate_cook_minutes(steps: List[Dict[str, Any]], explicit_cook: Optional[int]) -> int:
    if explicit_cook is not None and explicit_cook >= 0:
        return explicit_cook
    total_sec = sum(int(st.get("duration_sec") or 0) for st in steps if st.get("duration_sec"))
    if total_sec > 0:
        return max(10, min(240, int(round(total_sec / 60))))
    return 25


def _parse_json_recipe_object(
    obj: Dict[str, Any],
    *,
    id_key: str,
    fallback_source: str,
    fallback_url: str,
    default_servings: int,
    source_type: str,
) -> Optional[Dict[str, Any]]:
    if not isinstance(obj, dict):
        return None
    low = {str(k).strip().lower(): v for k, v in obj.items()}

    title = str(low.get("title") or low.get("name") or "").strip()
    if not title or len(title) < 2:
        return None

    raw_ings = low.get("ingredients") or low.get("recipeingredient") or []
    if not isinstance(raw_ings, list) or not raw_ings:
        return None

    raw_steps = (
        low.get("directions")
        or low.get("method")
        or low.get("steps")
        or low.get("instructions")
        or low.get("recipeinstructions")
        or []
    )
    if not isinstance(raw_steps, list) and not isinstance(raw_steps, str):
        return None

    ingredients: List[Dict[str, Any]] = []
    for item in raw_ings:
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
    if not ingredients:
        return None

    if isinstance(raw_steps, str):
        steps = _flatten_instructions(raw_steps)
    else:
        steps = []
        for idx, st in enumerate(raw_steps, 1):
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
    if not steps:
        return None

    rec_url = str(low.get("url") or fallback_url or "").strip()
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
    raw_tags = low.get("tags") or low.get("keywords") or []
    if isinstance(raw_tags, str):
        tags = [t.strip() for t in raw_tags.split(",") if t.strip()]
    elif isinstance(raw_tags, list):
        tags = [str(t).strip() for t in raw_tags if str(t).strip()]
    else:
        tags = []
    if author and author.lower() not in [t.lower() for t in tags]:
        tags.append(author)

    category_raw = low.get("category") or low.get("recipecategory")
    if isinstance(category_raw, list) and category_raw:
        category = str(category_raw[0]).strip()
    elif isinstance(category_raw, str) and category_raw.strip():
        category = category_raw.strip()
    else:
        category = _infer_category(title, tags)

    cuisine_raw = low.get("cuisine") or low.get("recipecuisine") or ""
    cuisine = (
        str(cuisine_raw[0]).strip()
        if isinstance(cuisine_raw, list) and cuisine_raw
        else str(cuisine_raw or "").strip()
    )

    servings = _parse_int_opt(low.get("servings") or low.get("recipeyield")) or default_servings
    prep_m = _parse_int_opt(low.get("prep_minutes")) or _parse_iso_minutes(low.get("preptime")) or 15
    explicit_cook = _parse_int_opt(low.get("cook_minutes")) or _parse_iso_minutes(low.get("cooktime"))
    cook_m = _estimate_cook_minutes(steps, explicit_cook)

    nut = low.get("nutrition") if isinstance(low.get("nutrition"), dict) else {}
    calories = _parse_int_opt(low.get("calories") or nut.get("calories"))
    protein_g = _parse_int_opt(low.get("protein_g") or nut.get("proteinContent"))
    carbs_g = _parse_int_opt(low.get("carbs_g") or nut.get("carbohydrateContent"))
    fat_g = _parse_int_opt(low.get("fat_g") or nut.get("fatContent"))
    image_url = _extract_image_url(low.get("image") or low.get("image_url"))

    subtitle_parts = [p for p in (source_domain, f"by {author}" if author and author != source_domain else "") if p]
    subtitle = " · ".join(subtitle_parts)

    draft = {
        "title": title,
        "subtitle": subtitle,
        "description": description,
        "cuisine": cuisine,
        "category": category,
        "servings": max(1, min(48, servings)),
        "prep_minutes": max(0, prep_m),
        "cook_minutes": max(0, cook_m),
        "ingredients": ingredients,
        "steps": steps,
        "tags": tags[:12],
        "equipment": [],
        "calories": calories,
        "protein_g": protein_g,
        "carbs_g": carbs_g,
        "fat_g": fat_g,
        "source_type": source_type,
        "source_url": rec_url,
        "image_url": image_url,
        "notes": f"Author: {author}" if author else "",
    }

    return {
        "id_key": id_key,
        "title": title,
        "source": source_domain,
        "author": author,
        "language": language,
        "category": category,
        "tags": tags[:12],
        "ingredient_count": len(ingredients),
        "step_count": len(steps),
        "total_minutes": prep_m + cook_m,
        "source_url": rec_url,
        "_search_blob": " ".join(
            [title, source_domain, author, description, " ".join(tags), " ".join(i["item"] for i in ingredients)]
        ).lower(),
        "draft": draft,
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

    return _parse_json_recipe_object(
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
        # Dict keyed by recipe id/slug
        vals = [v for v in parsed.values() if isinstance(v, dict)]
        if vals and any(any(k in v for k in ("ingredients", "Ingredients", "title", "name", "Name")) for v in vals[:5]):
            return vals
    return []


def parse_dataset_bytes(
    payload_bytes: bytes,
    content_kind: str,
    *,
    source_label: str,
    branch: str,
    default_servings: int,
    source_type: str,
) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()

    def _add_entry(rec: Optional[Dict[str, Any]]) -> None:
        if rec is None:
            return
        k = rec["id_key"]
        if k in seen_ids:
            return
        seen_ids.add(k)
        entries.append(rec)

    gh_info = parse_github_repo_spec(source_label)

    if content_kind == "zip":
        try:
            zf = zipfile.ZipFile(io.BytesIO(payload_bytes))
        except zipfile.BadZipFile as exc:
            raise ValueError(f"Downloaded ZIP archive is corrupted: {exc}") from exc

        with zf:
            for member in zf.namelist():
                if member.endswith("/"):
                    continue
                rel_path = member.split("/", 1)[1] if "/" in member else member
                low_rel = rel_path.lower()
                if not low_rel.endswith((".json", ".jsonl", ".ndjson", ".md")):
                    continue

                try:
                    text = zf.read(member).decode("utf-8", errors="ignore")
                except Exception:
                    continue

                blob_url = (
                    f"https://github.com/{gh_info[0]}/{gh_info[1]}/blob/{branch}/{rel_path}"
                    if gh_info is not None
                    else ""
                )

                if low_rel.endswith(".md"):
                    _add_entry(
                        _parse_markdown_recipe(
                            text,
                            id_key=rel_path,
                            rel_path=rel_path,
                            fallback_source=source_label,
                            blob_url=blob_url,
                            default_servings=default_servings,
                            source_type=source_type,
                        )
                    )
                    continue

                # JSON or JSONL inside zip
                objs: List[Dict[str, Any]] = []
                try:
                    parsed = json.loads(text)
                    objs = _extract_list_from_parsed_json(parsed)
                except Exception:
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
                    rec_key = rel_path if single else f"{rel_path}#{idx}"
                    _add_entry(
                        _parse_json_recipe_object(
                            obj,
                            id_key=rec_key,
                            fallback_source=source_label,
                            fallback_url=blob_url,
                            default_servings=default_servings,
                            source_type=source_type,
                        )
                    )
        return entries

    # Single JSON or JSONL payload
    text = payload_bytes.decode("utf-8", errors="ignore")
    objs = []
    if content_kind == "json":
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

    for idx, obj in enumerate(objs):
        _add_entry(
            _parse_json_recipe_object(
                obj,
                id_key=f"item#{idx}",
                fallback_source=source_label,
                fallback_url="",
                default_servings=default_servings,
                source_type=source_type,
            )
        )
    return entries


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
    label, used_branch, src_type, raw_bytes, kind = _fetch_dataset_payload(clean, branch=branch)
    entries = parse_dataset_bytes(
        raw_bytes,
        kind,
        source_label=label,
        branch=used_branch,
        default_servings=settings["default_servings"],
        source_type=src_type,
    )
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
) -> List[Dict[str, Any]]:
    ql = (query or "").strip().lower()
    tl = (tag or "").strip().lower()
    sl = (source_filter or "").strip().lower()
    ll = (language or "").strip().lower()
    cl = (category or "").strip().lower()

    out: List[Dict[str, Any]] = []
    for e in entries:
        if ll and ll != "all" and not e["language"].lower().startswith(ll):
            continue
        if sl and sl != "all" and e["source"].lower() != sl:
            continue
        if cl and cl != "all" and e["category"].lower() != cl:
            continue
        if tl and tl != "all" and not any(t.lower() == tl for t in e["tags"]):
            continue
        if ql and ql not in e["_search_blob"]:
            continue
        out.append(e)
    return out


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
    limit: int = 60,
    offset: int = 0,
) -> Dict[str, Any]:
    lang_counts = Counter(e["language"] for e in entries if e["language"])
    src_counts = Counter(e["source"] for e in entries if e["source"])
    cat_counts = Counter(e["category"] for e in entries if e["category"])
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
    )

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

    safe_offset = max(0, int(offset))
    safe_limit = max(1, min(200, int(limit)))
    page = filtered[safe_offset : safe_offset + safe_limit]

    items = []
    for e in page:
        t_low = e["title"].strip().lower()
        u_low = (e["source_url"] or "").strip().lower()
        items.append(
            {
                "id_key": e["id_key"],
                "title": e["title"],
                "source": e["source"],
                "author": e["author"],
                "language": e["language"],
                "category": e["category"],
                "tags": e["tags"],
                "ingredient_count": e["ingredient_count"],
                "step_count": e["step_count"],
                "total_minutes": e["total_minutes"],
                "source_url": e["source_url"],
                "already_in_vault": bool(t_low in existing_titles or (u_low and u_low in existing_urls)),
            }
        )

    return {
        "source_key": source_key,
        "source_label": label,
        "branch": branch,
        "total_in_dataset": len(entries),
        "filtered_count": len(filtered),
        "languages": [{"value": k, "count": v} for k, v in lang_counts.most_common(20)],
        "top_sources": [{"value": k, "count": v} for k, v in src_counts.most_common(25)],
        "categories": [{"value": k, "count": v} for k, v in cat_counts.most_common(12)],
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
        limit=limit,
        offset=offset,
    )


def preview_uploaded_dataset(
    chef_conn: sqlite3.Connection,
    *,
    filename: str,
    raw_bytes: bytes,
    limit: int = 60,
) -> Dict[str, Any]:
    if not raw_bytes:
        raise ValueError("Uploaded dataset file is empty.")
    if len(raw_bytes) > _MAX_DOWNLOAD_BYTES:
        raise ValueError("Uploaded dataset file exceeds 65 MB limit.")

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

    digest = hashlib.sha256(raw_bytes).hexdigest()[:12]
    source_key = f"upload:{digest}"
    cache_key = f"{source_key}|"
    _DATASET_CATALOG_CACHE[cache_key] = {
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
    limit: int = 100,
    skip_duplicates: bool = True,
) -> Dict[str, Any]:
    label, used_branch, entries = _load_or_fetch_catalog(chef_conn, source, branch=branch)
    if id_keys:
        wanted = set(id_keys)
        selected = [e for e in entries if e["id_key"] in wanted]
    else:
        filtered = _filter_catalog_entries(
            entries,
            query=query,
            tag=tag,
            source_filter=source_filter,
            language=language,
            category=category,
        )
        selected = filtered[: max(1, min(1000, int(limit)))]

    res = bulk_create_recipes(
        chef_conn,
        [e["draft"] for e in selected],
        skip_duplicates=skip_duplicates,
    )
    return {
        "source_label": label,
        "branch": used_branch,
        "total_matched": len(selected),
        "imported_count": res["imported_count"],
        "skipped_duplicates": res["skipped_duplicates"],
        "sample_titles": res["sample_titles"],
    }
