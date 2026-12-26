from __future__ import annotations

from html.parser import HTMLParser
import html
import io
import json
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image
import requests

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except Exception:
    pass

from ...core.database import get_core_settings
from ...core.llm import (
    DEFAULT_GEMINI_MODEL,
    call_gemini_multimodal_json,
    call_local_vision_json,
    get_effective_input_char_budget,
    get_last_llm_model_used,
    require_gemini_key,
)
from youtube_transcript_api import YouTubeTranscriptApi
from ...core.url_safety import validate_outbound_url
from ..stocks.youtube import _fetch_transcript_text, _fetch_video_oembed, extract_video_id
from .ai_chef import (
    _call_chef_llm_json,
    _parse_int_opt,
    _recipe_json_schema_prompt,
    estimate_recipe_nutrition,
    normalize_recipe_draft,
)
from .db import classify_aisle, get_chef_settings, parse_step_duration_seconds
from .nutrition_engine import clean_image_url

_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
_JSONLD_SCRIPT_RE = re.compile(
    r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
_ISO_DURATION_RE = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", re.IGNORECASE)
_HTML_NOISE_RE = re.compile(r"<(?:script|style|noscript|svg|nav|footer)[^>]*>.*?</(?:script|style|noscript|svg|nav|footer)>", re.IGNORECASE | re.DOTALL)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")

_KNOWN_UNITS = {
    "cup", "cups", "tbsp", "tbsps", "tablespoon", "tablespoons",
    "tsp", "tsps", "teaspoon", "teaspoons", "oz", "ounce", "ounces",
    "lb", "lbs", "pound", "pounds", "g", "gram", "grams", "kg",
    "ml", "l", "liter", "liters", "clove", "cloves", "can", "cans",
    "pinch", "dash", "bunch", "bunches", "sprig", "sprigs", "stalk", "stalks",
    "slice", "slices", "piece", "pieces", "head", "heads", "package", "pkg",
}

_UNICODE_FRAC = {
    "½": "1/2",
    "⅓": "1/3",
    "⅔": "2/3",
    "¼": "1/4",
    "¾": "3/4",
    "⅛": "1/8",
    "⅜": "3/8",
    "⅝": "5/8",
    "⅞": "7/8",
}


class _MetaTitleParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_title = False
        self.title_chunks: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        if tag.lower() == "title":
            self.in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self.in_title = False

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_chunks.append(data)


def _parse_iso_minutes(raw: Any) -> Optional[int]:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return int(round(raw))
    s = str(raw).strip().upper()
    if not s:
        return None
    m = _ISO_DURATION_RE.match(s)
    if m and any(m.groups()):
        days = int(m.group(1) or 0)
        hrs = int(m.group(2) or 0)
        mins = int(m.group(3) or 0)
        secs = int(m.group(4) or 0)
        return days * 1440 + hrs * 60 + mins + (1 if secs >= 30 else 0)
    return _parse_int_opt(s)


def _parse_amount_token(tok: str) -> Optional[float]:
    s = tok.strip()
    for ch, rep in _UNICODE_FRAC.items():
        s = s.replace(ch, f" {rep}")
    s = _WS_RE.sub(" ", s).strip()
    if not s:
        return None
    parts = s.split()
    total = 0.0
    for p in parts:
        if "/" in p:
            num, den = p.split("/", 1)
            try:
                d = float(den)
                if d != 0:
                    total += float(num) / d
            except ValueError:
                return None
        else:
            try:
                total += float(p)
            except ValueError:
                return None
    return round(total, 3)


def parse_ingredient_line(line: str) -> Dict[str, Any]:
    raw = html.unescape(str(line or ""))
    for ch, rep in _UNICODE_FRAC.items():
        raw = raw.replace(ch, f" {rep} ")
    clean = _WS_RE.sub(" ", raw).strip()

    prep = ""
    if "," in clean:
        head, tail = clean.split(",", 1)
        if len(head.strip()) >= 3:
            clean = head.strip()
            prep = tail.strip()

    # Match leading numeric quantity like '1 1/2', '2.5', '1/4', optionally range '1-2'
    m_qty = re.match(r"^(\d+(?:\s+\d+/\d+|/\d+|\.\d+)?)\s*(?:[-–]\s*\d+(?:\s+\d+/\d+|/\d+|\.\d+)?)?\s+(.*)$", clean)
    amount: Optional[float] = None
    unit = ""
    item_text = clean
    if m_qty:
        amount = _parse_amount_token(m_qty.group(1))
        rest = m_qty.group(2).strip()
        words = rest.split(" ", 1)
        first_clean = words[0].lower().rstrip(".,")
        if first_clean in _KNOWN_UNITS and len(words) > 1:
            unit = words[0].rstrip(".")
            item_text = words[1].strip()
        else:
            item_text = rest

    optional = False
    if re.search(r"\boptional\b", f"{item_text} {prep}", re.IGNORECASE):
        optional = True

    return {
        "amount": amount,
        "unit": unit,
        "item": item_text or clean,
        "prep": prep,
        "aisle": classify_aisle(item_text or clean),
        "optional": optional,
    }


def _find_recipe_jsonld(node: Any) -> Optional[Dict[str, Any]]:
    if isinstance(node, list):
        for item in node:
            found = _find_recipe_jsonld(item)
            if found:
                return found
        return None
    if isinstance(node, dict):
        t = node.get("@type")
        types = [str(t).lower()] if isinstance(t, str) else [str(x).lower() for x in t] if isinstance(t, list) else []
        if any(x == "recipe" or x.endswith(":recipe") for x in types):
            return node
        if "@graph" in node:
            return _find_recipe_jsonld(node["@graph"])
    return None


def _extract_image_url(val: Any) -> str:
    if isinstance(val, str):
        return clean_image_url(val)
    if isinstance(val, list) and val:
        return _extract_image_url(val[0])
    if isinstance(val, dict):
        return clean_image_url(str(val.get("url") or val.get("contentUrl") or ""))
    return ""


def _flatten_instructions(raw: Any) -> List[Dict[str, Any]]:
    steps: List[Dict[str, Any]] = []

    def _walk(node: Any) -> None:
        if isinstance(node, str):
            for chunk in re.split(r"\n+", node):
                t = _WS_RE.sub(" ", html.unescape(chunk)).strip()
                if t:
                    steps.append(
                        {
                            "step_num": len(steps) + 1,
                            "instruction": t,
                            "duration_sec": parse_step_duration_seconds(t),
                            "tip": "",
                        }
                    )
        elif isinstance(node, list):
            for item in node:
                _walk(item)
        elif isinstance(node, dict):
            if "itemListElement" in node:
                _walk(node["itemListElement"])
            else:
                text = str(node.get("text") or node.get("name") or "").strip()
                if text:
                    t = _WS_RE.sub(" ", html.unescape(text)).strip()
                    steps.append(
                        {
                            "step_num": len(steps) + 1,
                            "instruction": t,
                            "duration_sec": parse_step_duration_seconds(t),
                            "tip": "",
                        }
                    )

    _walk(raw)
    return steps


def _extract_recipe_jsonld_from_html(html_text: str) -> Optional[Dict[str, Any]]:
    for match in _JSONLD_SCRIPT_RE.finditer(html_text or ""):
        raw_json = (match.group(1) or "").strip()
        if not raw_json:
            continue
        try:
            parsed_ld = json.loads(raw_json)
        except Exception:
            continue
        recipe_ld = _find_recipe_jsonld(parsed_ld)
        if recipe_ld:
            return recipe_ld
    return None


def _looks_like_bot_interstitial(plain_text: str) -> bool:
    low = (plain_text or "").lower()
    if len(low) < 200:
        return True
    if len(low) < 900 and any(
        marker in low
        for marker in (
            "just a moment",
            "enable javascript",
            "checking your browser",
            "access denied",
            "cf-browser-verification",
            "verify you are human",
        )
    ):
        return True
    return False


def scrape_recipe_from_url(
    core_conn: sqlite3.Connection,
    chef_conn: sqlite3.Connection,
    url: str,
) -> Dict[str, Any]:
    from ...core.firecrawl_client import resolve_firecrawl_api_key, scrape_url_with_firecrawl

    safe_url = validate_outbound_url(url)
    settings = get_chef_settings(chef_conn)
    html_text = ""
    fetch_error = ""
    used_firecrawl = False
    fc_markdown = ""
    fc_title = ""

    try:
        resp = requests.get(safe_url, headers=_HEADERS, timeout=15)
        resp.encoding = "utf-8"
        if resp.status_code == 200 and resp.text:
            html_text = resp.text
        else:
            fetch_error = f"Failed to download recipe URL (HTTP {resp.status_code})."
    except requests.RequestException as exc:
        fetch_error = f"Could not fetch recipe URL: {exc}"

    # 1. Try schema.org JSON-LD from free HTTP fetch first
    recipe_ld: Optional[Dict[str, Any]] = (
        _extract_recipe_jsonld_from_html(html_text) if html_text else None
    )

    plain = ""
    if not recipe_ld and html_text:
        stripped = _HTML_NOISE_RE.sub(" ", html_text)
        plain = _WS_RE.sub(" ", html.unescape(_HTML_TAG_RE.sub(" ", stripped))).strip()

    # 1b. Fallback to local Atlas Scraper gateway first (free Chrome / curl_cffi), then Firecrawl
    needs_firecrawl = not recipe_ld and (not html_text or _looks_like_bot_interstitial(plain))
    if needs_firecrawl:
        from ...core.atlas_scraper import fetch_via_atlas_scraper, get_atlas_scraper_url

        if get_atlas_scraper_url():
            as_res = fetch_via_atlas_scraper(safe_url, include_html=True, only_main_content=False)
            if as_res:
                as_html = str(as_res.get("html") or "")
                as_md = str(as_res.get("markdown") or "").strip()
                as_title = str(as_res.get("title") or "").strip()
                if as_html:
                    found_ld = _extract_recipe_jsonld_from_html(as_html)
                    if found_ld or not html_text:
                        recipe_ld = found_ld
                        html_text = as_html
                if as_md and not fc_markdown:
                    fc_markdown = as_md
                if as_title and not fc_title:
                    fc_title = as_title
                used_firecrawl = bool(recipe_ld or fc_markdown)
                needs_firecrawl = not recipe_ld and not fc_markdown

    if needs_firecrawl:
        if resolve_firecrawl_api_key(core_conn):
            try:
                fc_res = scrape_url_with_firecrawl(
                    core_conn,
                    safe_url,
                    formats=("markdown", "html"),
                    only_main_content=False,
                )
                fc_html = str(fc_res.get("html") or "")
                fc_markdown = str(fc_res.get("markdown") or "").strip()
                fc_title = str(fc_res.get("title") or "").strip()
                if fc_html:
                    recipe_ld = _extract_recipe_jsonld_from_html(fc_html)
                    if recipe_ld or not html_text:
                        html_text = fc_html
                used_firecrawl = True
            except Exception as fc_exc:
                if not html_text:
                    raise ValueError(
                        f"{fetch_error} Firecrawl fallback also failed: {fc_exc}"
                    ) from fc_exc
        elif not html_text:
            raise ValueError(
                f"{fetch_error} Add a Firecrawl API key in System Settings to unlock blocked or JS-heavy recipe sites."
            )

    if recipe_ld:
        title = html.unescape(str(recipe_ld.get("name") or "Imported Recipe")).strip()
        desc = _WS_RE.sub(" ", html.unescape(str(recipe_ld.get("description") or ""))).strip()[:400]
        servings = _parse_int_opt(recipe_ld.get("recipeYield")) or settings["default_servings"]
        prep_m = _parse_iso_minutes(recipe_ld.get("prepTime"))
        cook_m = _parse_iso_minutes(recipe_ld.get("cookTime"))
        total_m = _parse_iso_minutes(recipe_ld.get("totalTime"))
        if cook_m is None and total_m is not None:
            cook_m = max(0, total_m - (prep_m or 0))

        raw_ings = recipe_ld.get("recipeIngredient") or []
        ingredients = [
            parse_ingredient_line(str(x))
            for x in raw_ings
            if str(x).strip()
        ]
        steps = _flatten_instructions(recipe_ld.get("recipeInstructions"))

        cuisine_raw = recipe_ld.get("recipeCuisine")
        cuisine = (
            str(cuisine_raw[0]).strip()
            if isinstance(cuisine_raw, list) and cuisine_raw
            else str(cuisine_raw or "").strip()
        )
        cat_raw = recipe_ld.get("recipeCategory")
        category = (
            str(cat_raw[0]).strip()
            if isinstance(cat_raw, list) and cat_raw
            else str(cat_raw or "Dinner").strip() or "Dinner"
        )
        nut = recipe_ld.get("nutrition") if isinstance(recipe_ld.get("nutrition"), dict) else {}
        calories = _parse_int_opt(nut.get("calories"))
        protein_g = _parse_int_opt(nut.get("proteinContent"))
        carbs_g = _parse_int_opt(nut.get("carbohydrateContent"))
        fat_g = _parse_int_opt(nut.get("fatContent"))
        image_url = _extract_image_url(recipe_ld.get("image"))

        if calories is None and ingredients:
            try:
                est = estimate_recipe_nutrition(
                    core_conn,
                    title=title,
                    servings=servings,
                    ingredients=ingredients,
                )
                calories = est.get("calories")
                protein_g = protein_g or est.get("protein_g")
                carbs_g = carbs_g or est.get("carbs_g")
                fat_g = fat_g or est.get("fat_g")
            except Exception:
                pass

        draft = normalize_recipe_draft(
            {
                "title": title,
                "subtitle": f"Imported from {safe_url.split('/')[2]}",
                "description": desc,
                "cuisine": cuisine,
                "category": category,
                "servings": servings,
                "prep_minutes": prep_m if prep_m is not None else 15,
                "cook_minutes": cook_m if cook_m is not None else 25,
                "ingredients": ingredients,
                "steps": steps,
                "calories": calories,
                "protein_g": protein_g,
                "carbs_g": carbs_g,
                "fat_g": fat_g,
                "image_url": image_url,
            },
            default_servings=settings["default_servings"],
            source_type="url",
            source_url=safe_url,
            image_url=image_url,
        )
        draft["model_used"] = "schema.org/json-ld (firecrawl)" if used_firecrawl else "schema.org/json-ld"
        return draft

    # 2. Fallback: extract clean text / Firecrawl Markdown and structure via LLM
    page_title = fc_title
    if not page_title and html_text:
        parser = _MetaTitleParser()
        try:
            parser.feed(html_text[:30000])
        except Exception:
            pass
        page_title = _WS_RE.sub(" ", "".join(parser.title_chunks)).strip()

    content_text = fc_markdown if (used_firecrawl and fc_markdown) else plain
    if not content_text and html_text:
        stripped = _HTML_NOISE_RE.sub(" ", html_text)
        content_text = _WS_RE.sub(" ", html.unescape(_HTML_TAG_RE.sub(" ", stripped))).strip()
    if len(content_text) < 100:
        raise ValueError("Could not extract readable recipe text from that webpage.")

    prompt = (
        "Extract the structured cooking recipe from this webpage text (ignoring blog filler).\n"
        f"Page Title: {page_title}\n"
        f"Source URL: {safe_url}\n"
        f"Default Servings if unspecified: {settings['default_servings']}\n\n"
        f"Webpage Text:\n{content_text[:16000]}\n\n"
        + _recipe_json_schema_prompt()
    )
    parsed, model_used = _call_chef_llm_json(core_conn, prompt, temperature=0.2, timeout=75)
    draft = normalize_recipe_draft(
        parsed,
        default_servings=settings["default_servings"],
        source_type="url",
        source_url=safe_url,
    )
    draft["model_used"] = f"{model_used} (firecrawl)" if used_firecrawl else model_used
    return draft


def _fetch_timestamped_transcript_text(video_id: str) -> str:
    """Return a clean transcript interleaved with [MM:SS] markers roughly every 18 seconds."""
    if hasattr(YouTubeTranscriptApi, "fetch"):
        api = YouTubeTranscriptApi()
        items = list(api.fetch(video_id, languages=["en", "en-US", "en-GB"]))
    else:
        items = list(YouTubeTranscriptApi.get_transcript(video_id, languages=["en", "en-US", "en-GB"]))

    chunks: List[str] = []
    last_marker_sec = -999
    for sn in items:
        text = (
            getattr(sn, "text", None)
            if not isinstance(sn, dict)
            else sn.get("text")
        ) or ""
        clean = re.sub(r"\s+", " ", str(text)).strip()
        if not clean:
            continue
        start_val = (
            getattr(sn, "start", None)
            if not isinstance(sn, dict)
            else sn.get("start")
        )
        start_sec = int(float(start_val)) if start_val is not None else 0
        if start_sec - last_marker_sec >= 18:
            mins, secs = divmod(max(0, start_sec), 60)
            chunks.append(f"[{mins:02d}:{secs:02d}] {clean}")
            last_marker_sec = start_sec
        else:
            chunks.append(clean)

    joined = " ".join(chunks).strip()
    if not joined:
        raise ValueError("Transcript was empty for this video.")
    return joined


def import_recipe_from_youtube(
    core_conn: sqlite3.Connection,
    chef_conn: sqlite3.Connection,
    url_or_id: str,
) -> Dict[str, Any]:
    vid = extract_video_id(url_or_id)
    if not vid:
        raise ValueError(f"Invalid YouTube URL or video ID: '{url_or_id}'")
    meta = _fetch_video_oembed(vid)
    try:
        transcript = _fetch_timestamped_transcript_text(vid)
    except Exception:
        try:
            transcript = _fetch_transcript_text(vid)
        except Exception as exc:
            raise ValueError(f"Could not fetch transcript for YouTube video {vid}: {exc}") from exc

    settings = get_chef_settings(chef_conn)
    budget = get_effective_input_char_budget(
        core_conn, "chef", cloud_chars=28000, local_min_chars=16000, local_max_chars=96000
    )
    prompt = (
        "You are a culinary recipe producer turning a cooking video transcript into an exact, cookable recipe.\n"
        f"Video Title: {meta['title']}\n"
        f"Channel: {meta['channel_name']}\n"
        f"Default servings if unclear: {settings['default_servings']}\n"
        "The transcript includes [MM:SS] timestamp markers. For each step, set `video_timestamp_sec` "
        "(integer seconds) matching when that technique starts in the video, or null if unclear.\n\n"
        f"Transcript:\n{transcript[:budget]}\n\n"
        + _recipe_json_schema_prompt()
    )
    parsed, model_used = _call_chef_llm_json(core_conn, prompt, temperature=0.25, timeout=90)
    canonical_url = f"https://www.youtube.com/watch?v={vid}"
    draft = normalize_recipe_draft(
        parsed,
        default_servings=settings["default_servings"],
        source_type="youtube",
        source_url=canonical_url,
        video_url=canonical_url,
        image_url=meta.get("thumbnail_url") or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
    )
    draft["model_used"] = model_used
    return draft


def _image_bytes_to_jpeg(raw_bytes: bytes, max_dim: int = 1600) -> bytes:
    if not raw_bytes:
        raise ValueError("Uploaded image file is empty.")
    try:
        with Image.open(io.BytesIO(raw_bytes)) as src_img:
            if src_img.mode not in ("RGB", "L"):
                img = src_img.convert("RGB")
            elif src_img.mode == "L":
                img = src_img.convert("RGB")
            else:
                img = src_img.copy()
    except Exception as exc:
        raise ValueError(f"Unsupported or corrupted image file: {exc}") from exc
    w, h = img.size
    if max(w, h) > max_dim:
        scale = max_dim / float(max(w, h))
        img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88, optimize=True)
    return buf.getvalue()


def _call_chef_vision_json(
    core_conn: sqlite3.Connection,
    prompt: str,
    jpeg_bytes: bytes,
) -> Tuple[Dict[str, Any], str]:
    core_cfg = get_core_settings(core_conn)
    local_enabled = bool(core_cfg.get("local_llm_enabled", False))
    api_key = ""
    try:
        api_key = require_gemini_key(core_conn, app_id="chef")
    except ValueError:
        api_key = ""

    if local_enabled:
        try:
            return call_local_vision_json(
                core_conn,
                prompt,
                [jpeg_bytes],
                image_labels=["Uploaded image"],
                temperature=0.15,
                timeout=90,
            )
        except Exception:
            if not api_key:
                raise

    if api_key:
        parsed = call_gemini_multimodal_json(
            api_key,
            prompt,
            "image/jpeg",
            jpeg_bytes,
            temperature=0.15,
            timeout=60,
        )
        return parsed, (get_last_llm_model_used() or DEFAULT_GEMINI_MODEL)

    raise ValueError(
        "Enable Local Vision LLM (e.g. Gemma 4) or configure a Gemini API key in System Settings to scan photos."
    )


def extract_recipe_from_photo(
    core_conn: sqlite3.Connection,
    chef_conn: sqlite3.Connection,
    file_bytes: bytes,
) -> Dict[str, Any]:
    jpeg_bytes = _image_bytes_to_jpeg(file_bytes)
    settings = get_chef_settings(chef_conn)
    prompt = (
        "Read the recipe shown in this image (cookbook page, handwritten recipe card, or screenshot) accurately.\n"
        f"Default servings if unspecified: {settings['default_servings']}.\n"
        "Estimate calories/macros per serving realistically if not printed.\n\n"
        + _recipe_json_schema_prompt()
    )
    parsed, model_used = _call_chef_vision_json(core_conn, prompt, jpeg_bytes)
    draft = normalize_recipe_draft(
        parsed,
        default_servings=settings["default_servings"],
        source_type="photo",
    )
    draft["model_used"] = model_used
    return draft


def extract_ingredients_from_photo(
    core_conn: sqlite3.Connection,
    file_bytes: bytes,
) -> Dict[str, Any]:
    jpeg_bytes = _image_bytes_to_jpeg(file_bytes)
    prompt = (
        "Inspect this fridge, pantry shelf, or countertop photo and list every clearly identifiable cooking ingredient.\n"
        "Return a valid JSON object with key:\n"
        '- "ingredients": array of concise lowercase ingredient names (max 25, e.g. ["chicken thighs", "shallots", "heavy cream"])'
    )
    parsed, model_used = _call_chef_vision_json(core_conn, prompt, jpeg_bytes)
    raw_ings = parsed.get("ingredients") or []
    clean: List[str] = []
    seen: set[str] = set()
    if isinstance(raw_ings, list):
        for item in raw_ings:
            s = str(item).strip().lower()
            if s and s not in seen:
                seen.add(s)
                clean.append(s)
    return {"ingredients": clean[:25], "model_used": model_used}
