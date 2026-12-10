import base64
import random
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from ...core.llm import (
    _post_gemini_json,
    call_gemini_multimodal_json,
    call_local_loaded_json,
    require_gemini_key,
)
from .puzzles import compute_wordhunt_missed_summary
from .puzzles import (
    CROSSWORD_SIZE_SPECS,
    _GENERAL_CROSSWORD_FILLER,
    build_crossword_from_clue_list,
    encode_image_to_data_url,
    fetch_wikipedia_topic_image,
    pick_crossword_starter_cells,
)

MAX_UPLOAD_IMAGE_BYTES = 6 * 1024 * 1024


def _prepare_picture_context(
    include_picture: bool,
    picture_query: str,
    theme: str,
    hide_caption: bool,
    image_base64: Optional[str],
) -> Optional[Dict[str, Any]]:
    raw_b64 = (image_base64 or "").strip()
    if raw_b64:
        if "," in raw_b64 and raw_b64.lower().startswith("data:"):
            raw_b64 = raw_b64.split(",", 1)[1]
        try:
            raw_bytes = base64.b64decode(raw_b64, validate=True)
        except Exception as exc:
            raise ValueError("Uploaded photo is not valid base64 image data.") from exc
        if len(raw_bytes) > MAX_UPLOAD_IMAGE_BYTES:
            raise ValueError("Uploaded photo must be 6 MB or smaller.")
        try:
            data_url, jpeg_bytes, mime = encode_image_to_data_url(raw_bytes, max_dim=720)
        except Exception as exc:
            raise ValueError("Could not read uploaded photo (try PNG or JPEG).") from exc
        return {
            "data_url": data_url,
            "jpeg_bytes": jpeg_bytes,
            "mime_type": mime,
            "caption": (picture_query or theme).strip(),
            "subject": theme,
            "hide_caption": bool(hide_caption),
            "is_upload": True,
        }

    clean_q = (picture_query or "").strip()
    if include_picture or clean_q:
        lookup = clean_q or theme
        fetched = fetch_wikipedia_topic_image(lookup)
        if not fetched or not fetched.get("data_url"):
            return None
        return {
            "data_url": fetched["data_url"],
            "jpeg_bytes": None,
            "mime_type": None,
            "caption": fetched["caption"],
            "subject": theme,
            "hide_caption": bool(hide_caption),
            "is_upload": False,
            "lookup": lookup,
        }

    return None


def _invoke_gemini(
    api_key: str,
    prompt: str,
    pic_ctx: Optional[Dict[str, Any]],
    temperature: float = 0.35,
) -> Dict[str, Any]:
    if pic_ctx and pic_ctx.get("jpeg_bytes"):
        return call_gemini_multimodal_json(
            api_key,
            prompt,
            pic_ctx["mime_type"],
            pic_ctx["jpeg_bytes"],
            temperature=temperature,
            timeout=50,
        )
    return _post_gemini_json(api_key, [{"text": prompt}], temperature=temperature, timeout=45)


def _attach_picture_metadata(
    puzzle: Dict[str, Any],
    pic_ctx: Optional[Dict[str, Any]],
) -> None:
    if not pic_ctx or not pic_ctx.get("data_url"):
        return
    puzzle["image_data_url"] = pic_ctx["data_url"]
    puzzle["image_caption"] = pic_ctx["caption"]
    puzzle["image_subject"] = pic_ctx["subject"]
    puzzle["hide_caption_until_solved"] = bool(pic_ctx.get("hide_caption", True))


def generate_custom_theme_puzzle(
    core_conn: sqlite3.Connection,
    game_type: str,
    theme: str,
    size: str = "quick",
    difficulty: str = "medium",
    include_picture: bool = False,
    picture_query: str = "",
    hide_caption: bool = True,
    image_base64: Optional[str] = None,
) -> Dict[str, Any]:
    """Generate a custom themed puzzle via Gemini (optionally tied to a photo), validated before saving."""
    clean_theme = (theme or "").strip()
    if len(clean_theme) < 2:
        raise ValueError("Please enter a theme (at least 2 characters).")

    gt = (game_type or "").strip().lower()
    api_key = require_gemini_key(core_conn)
    pic_ctx = _prepare_picture_context(
        include_picture=include_picture,
        picture_query=picture_query,
        theme=clean_theme,
        hide_caption=hide_caption,
        image_base64=image_base64,
    )

    pic_instruction = ""
    if pic_ctx:
        if pic_ctx.get("is_upload"):
            pic_instruction = (
                "\n- IMPORTANT PICTURE REQUIREMENT: An image is attached and will be shown inside the game UI! "
                "Include 3 to 5 clues/items prefixed with '📷 ' that directly refer to visual details, people, "
                "objects, landmarks, or concepts visible in the attached photo."
            )
        else:
            pic_instruction = (
                f"\n- IMPORTANT PICTURE REQUIREMENT: A photo of '{pic_ctx['lookup']}' is shown alongside this game! "
                "Include 3 to 5 clues/items prefixed with '📷 ' that directly reference the pictured subject "
                f"('{pic_ctx['lookup']}') while weaving it into the broader theme '{clean_theme}'."
            )

    if gt == "crossword":
        raw_size = (size or "quick").strip().lower()
        clean_size = raw_size if raw_size in CROSSWORD_SIZE_SPECS else "quick"
        clean_diff = (difficulty or "medium").strip().lower()
        if clean_diff not in ("easy", "medium", "hard"):
            clean_diff = "medium"
        spec = CROSSWORD_SIZE_SPECS[clean_size]
        grid_dim = int(spec["grid_dim"])
        max_words = int(spec["max_words"])
        ask_count = "28 to 34" if grid_dim >= 13 else "22 to 26"
        diff_guide = {
            "easy": "Monday-style Easy: straightforward, direct clues and everyday approachable words.",
            "medium": "Wednesday-style Medium: crisp, playful clues with light puns and variety.",
            "hard": "Saturday-style Hard: clever wordplay/misdirection clues and rich evocative vocabulary.",
        }[clean_diff]
        prompt = (
            f"Create a playful, family-friendly themed crossword word bank about: '{clean_theme}'.\n"
            f"Difficulty style: {diff_guide}\n"
            "Return JSON with exact shape:\n"
            '{"title": "Short catch title", "entries": [{"word": "UPPERCASE", "clue": "Crisp crossword clue"}]}\n'
            "Rules:\n"
            f"- Provide {ask_count} entries so plenty of intersecting words fit.\n"
            f"- Every 'word' MUST be 3 to {grid_dim - 1} ASCII letters A-Z ONLY (no spaces, hyphens, apostrophes, or numbers).\n"
            "- Prefer common vowels (A, E, I, O, R, S, T, N, L) so words cross easily.\n"
            "- Keep clues fun, clear, and under 80 characters."
            + pic_instruction
        )
        raw = _invoke_gemini(api_key, prompt, pic_ctx, temperature=0.35)
        raw_entries = raw.get("entries") or []
        parsed_entries: List[Tuple[str, str]] = []
        for item in raw_entries:
            if not isinstance(item, dict):
                continue
            w = "".join(ch for ch in str(item.get("word") or "").upper() if "A" <= ch <= "Z")
            c = str(item.get("clue") or "").strip()
            if 3 <= len(w) <= grid_dim and c:
                parsed_entries.append((w, c))
        # Prioritize photo-clue entries first, then longest-first
        parsed_entries.sort(key=lambda pair: (0 if "📷" in pair[1] else 1, -len(pair[0])))
        if len(parsed_entries) < 5:
            raise ValueError("Gemini did not return enough valid crossword words for this theme.")
        if clean_size in ("midi", "standard", "sunday", "quick"):
            parsed_entries.extend(_GENERAL_CROSSWORD_FILLER)
        title = str(raw.get("title") or f"{clean_theme} Crossword").strip()
        if pic_ctx and pic_ctx.get("data_url") and not title.startswith("📷"):
            title = f"📷 {title}"
        puzzle = build_crossword_from_clue_list(
            title=title,
            theme=clean_theme,
            entries=parsed_entries,
            grid_size=grid_dim,
            size_label=clean_size,
            max_words=max_words,
        )
        puzzle["difficulty"] = clean_diff
        puzzle["starter_cells"] = (
            pick_crossword_starter_cells(puzzle, random.Random()) if clean_diff == "easy" else []
        )
        _attach_picture_metadata(puzzle, pic_ctx)
        if len(puzzle["clues"]["across"]) + len(puzzle["clues"]["down"]) < 4:
            raise ValueError("Generated words did not intersect densely enough; please try a slightly broader theme.")
        return {"title": title, "puzzle": puzzle}

    if gt == "connections":
        prompt = (
            f"Create a clever 4x4 Connections-style word grouping puzzle themed around: '{clean_theme}'.\n"
            "Return JSON with exact shape:\n"
            '{"title": "Short title", "groups": [\n'
            '  {"color": "yellow", "category": "Easiest obvious category", "items": ["W1", "W2", "W3", "W4"]},\n'
            '  {"color": "green", "category": "Medium category", "items": ["W5", "W6", "W7", "W8"]},\n'
            '  {"color": "blue", "category": "Trickier category", "items": ["W9", "W10", "W11", "W12"]},\n'
            '  {"color": "purple", "category": "Clever wordplay / fill-in-the-blank category", "items": ["W13", "W14", "W15", "W16"]}\n'
            "]}\n"
            "Rules:\n"
            "- Exactly 4 groups (yellow, green, blue, purple), each with exactly 4 distinct single words or short 1-2 word phrases.\n"
            "- All 16 items MUST be 100% unique (no duplicates across groups) and formatted UPPERCASE."
            + pic_instruction
        )
        raw = _invoke_gemini(api_key, prompt, pic_ctx, temperature=0.4)
        raw_groups = raw.get("groups") or []
        if not isinstance(raw_groups, list) or len(raw_groups) != 4:
            raise ValueError("Gemini Connections output must contain exactly 4 groups.")
        colors = ["yellow", "green", "blue", "purple"]
        groups: List[Dict[str, Any]] = []
        seen_items: set[str] = set()
        for idx, g in enumerate(raw_groups):
            if not isinstance(g, dict):
                raise ValueError("Invalid group object in Connections response.")
            cat = str(g.get("category") or "").strip()
            items = [str(x).strip().upper() for x in (g.get("items") or []) if str(x).strip()]
            if not cat or len(items) != 4:
                raise ValueError(f"Group {idx + 1} must have a category and 4 items.")
            for it in items:
                if it in seen_items:
                    raise ValueError(f"Duplicate item '{it}' in generated Connections puzzle.")
                seen_items.add(it)
            groups.append({"color": colors[idx], "category": cat, "items": items})

        tiles = [it for grp in groups for it in grp["items"]]
        random.shuffle(tiles)
        title = str(raw.get("title") or f"{clean_theme} Connections").strip()
        if pic_ctx and pic_ctx.get("data_url") and not title.startswith("📷"):
            title = f"📷 {title}"
        puzzle = {"title": title, "tiles": tiles, "groups": groups}
        _attach_picture_metadata(puzzle, pic_ctx)
        return {"title": title, "puzzle": puzzle}

    if gt == "trivia":
        prompt = (
            f"Create an 8-question couples couch trivia pack on the theme: '{clean_theme}'.\n"
            "Return JSON with exact shape:\n"
            '{"title": "Short trivia title", "questions": [\n'
            '  {"question": "...", "options": ["A", "B", "C", "D"], "correct_index": 0, "fun_fact": "One-sentence fun explanation"}\n'
            "]}\n"
            "Rules:\n"
            "- Exactly 8 engaging questions (mix of approachable & clever).\n"
            "- Each question MUST have exactly 4 distinct options and a valid integer correct_index (0, 1, 2, or 3)."
            + pic_instruction
        )
        raw = _invoke_gemini(api_key, prompt, pic_ctx, temperature=0.35)
        raw_qs = raw.get("questions") or []
        questions: List[Dict[str, Any]] = []
        for q in raw_qs:
            if not isinstance(q, dict):
                continue
            q_text = str(q.get("question") or "").strip()
            opts = [str(o).strip() for o in (q.get("options") or []) if str(o).strip()]
            cidx = q.get("correct_index")
            if q_text and len(opts) == 4 and isinstance(cidx, int) and 0 <= cidx <= 3:
                questions.append(
                    {
                        "category": clean_theme.lower().replace(" ", "_"),
                        "question": q_text,
                        "options": opts,
                        "correct_index": cidx,
                        "fun_fact": str(q.get("fun_fact") or "").strip(),
                    }
                )
        if len(questions) < 4:
            raise ValueError("Gemini returned too few valid trivia questions.")
        title = str(raw.get("title") or f"{clean_theme} Trivia").strip()
        if pic_ctx and pic_ctx.get("data_url") and not title.startswith("📷"):
            title = f"📷 {title}"
        puzzle = {"title": title, "category": clean_theme, "questions": questions[:10]}
        _attach_picture_metadata(puzzle, pic_ctx)
        return {"title": title, "puzzle": puzzle}

    if gt == "spectrum":
        prompt = (
            f"Create 8 playful opposing two-ended spectrum scales (like the party game Wavelength) themed around: '{clean_theme}'.\n"
            "Return JSON with exact shape:\n"
            '{"title": "Short title", "scales": [{"left": "Left extreme", "right": "Right extreme"}]}\n'
            "Rules:\n"
            "- Scales should spark fun debate and creative 1-to-3 word clues (e.g. 'Quiet' <-> 'Loud')."
            + pic_instruction
        )
        raw = _invoke_gemini(api_key, prompt, pic_ctx, temperature=0.45)
        raw_scales = raw.get("scales") or []
        rounds: List[Dict[str, Any]] = []
        for sc in raw_scales[:10]:
            if not isinstance(sc, dict):
                continue
            left = str(sc.get("left") or "").strip()
            right = str(sc.get("right") or "").strip()
            if left and right:
                rounds.append(
                    {
                        "round_num": len(rounds) + 1,
                        "left": left,
                        "right": right,
                        "target": random.randint(8, 92),
                    }
                )
        if len(rounds) < 4:
            raise ValueError("Gemini returned too few valid spectrum scales.")
        title = str(raw.get("title") or f"{clean_theme} Spectrum").strip()
        if pic_ctx and pic_ctx.get("data_url") and not title.startswith("📷"):
            title = f"📷 {title}"
        puzzle = {"title": title, "rounds": rounds}
        _attach_picture_metadata(puzzle, pic_ctx)
        return {"title": title, "puzzle": puzzle}

    raise ValueError(
        f"Custom AI themes are supported for crossword, connections, trivia, and spectrum (got '{game_type}')."
    )


def judge_freeform_round(
    conn: sqlite3.Connection,
    prompt_text: str,
    entries: List[Dict[str, str]],
) -> Tuple[Dict[str, Any], str]:
    """Use the currently loaded local model to judge free-form couch game answers."""
    clean_prompt = str(prompt_text or "").strip()
    if not clean_prompt:
        raise ValueError("Prompt or category is required for AI judging.")
    cleaned_entries = [
        {
            "player": str(e.get("player") or "").strip() or f"Player {idx + 1}",
            "answer": str(e.get("answer") or "").strip(),
        }
        for idx, e in enumerate(entries)
        if str(e.get("answer") or "").strip()
    ]
    if len(cleaned_entries) < 2:
        raise ValueError("Provide at least 2 player answers to judge.")

    formatted_entries = "\n".join(
        f"- {item['player']}: {item['answer']}" for item in cleaned_entries
    )
    llm_prompt = (
        "You are a witty, fair couch-party game judge.\n"
        f"Category / Prompt: {clean_prompt}\n"
        f"Player Submissions:\n{formatted_entries}\n\n"
        "Score each player from 0 to 10 (integer), pick one winner (player name), and write a brief humorous verdict.\n"
        "Return strict JSON matching:\n"
        "{\n"
        '  "winner": "<player name>",\n'
        '  "summary": "<1-2 sentence entertaining verdict>",\n'
        '  "scores": [\n'
        '    {"player": "<player name>", "score": 8, "commentary": "<short 1 sentence reason>"}\n'
        "  ]\n"
        "}\n"
    )
    raw, model_used = call_local_loaded_json(conn, llm_prompt, temperature=0.35, timeout=45)
    score_map: Dict[str, Dict[str, Any]] = {}
    for row in raw.get("scores") or []:
        if not isinstance(row, dict):
            continue
        pname = str(row.get("player") or "").strip()
        if pname:
            try:
                val = max(0, min(10, int(row.get("score", 5))))
            except (TypeError, ValueError):
                val = 5
            score_map[pname.lower()] = {
                "player": pname,
                "score": val,
                "commentary": str(row.get("commentary") or "").strip() or "Solid effort!",
            }

    normalized_scores: List[Dict[str, Any]] = []
    for item in cleaned_entries:
        matched = score_map.get(item["player"].lower())
        if matched:
            normalized_scores.append({
                "player": item["player"],
                "score": matched["score"],
                "commentary": matched["commentary"],
            })
        else:
            normalized_scores.append({
                "player": item["player"],
                "score": 6,
                "commentary": "Creative couch submission.",
            })

    winner = str(raw.get("winner") or "").strip()
    valid_players = {item["player"] for item in cleaned_entries}
    if winner not in valid_players:
        top = max(normalized_scores, key=lambda r: r["score"])
        winner = top["player"]

    return {
        "prompt": clean_prompt,
        "winner": winner,
        "summary": str(raw.get("summary") or "A close couch showdown!").strip(),
        "scores": normalized_scores,
    }, model_used


def pick_local_bot_trivia_move(
    conn: sqlite3.Connection,
    question: str,
    options: List[str],
    difficulty: str = "sharp",
) -> Tuple[int, str, str]:
    """Have the loaded local LLM select a Trivia option index and short banter."""
    if not options:
        raise ValueError("No trivia options available.")
    diff = str(difficulty or "sharp").strip().lower()
    style_hint = (
        "Answer carefully and pick the single best factual option."
        if diff == "sharp"
        else "Play casually like a fun couch friend; pick a plausible option."
    )
    numbered = "\n".join(f"{idx}: {opt}" for idx, opt in enumerate(options))
    llm_prompt = (
        f"Trivia Question: {question}\n"
        f"Options:\n{numbered}\n\n"
        f"Instruction: {style_hint}\n"
        "Return strict JSON:\n"
        '{"choice_index": 0, "quip": "<short playful 1-sentence couch remark>"}\n'
    )
    raw, model_used = call_local_loaded_json(conn, llm_prompt, temperature=0.25, timeout=30)
    try:
        idx = int(raw.get("choice_index", 0))
    except (TypeError, ValueError):
        idx = 0
    idx = max(0, min(len(options) - 1, idx))
    quip = str(raw.get("quip") or "Locked it in!").strip()
    return idx, quip, model_used


def pick_local_bot_wordhunt_moves(
    conn: sqlite3.Connection,
    board: List[List[str]],
    words_by_player: Dict[str, List[str]],
    difficulty: str = "sharp",
    max_words: int = 8,
) -> Tuple[List[str], str, str]:
    """Have the loaded local LLM pick valid Word Hunt words from the remaining board pool."""
    summary = compute_wordhunt_missed_summary(board, words_by_player, min_len=3, limit=40)
    missed = [str(item.get("word") or "").upper() for item in (summary.get("missed_words") or []) if item.get("word")]
    if not missed:
        return [], "Board looks picked clean!", "local-fallback"

    diff = str(difficulty or "sharp").strip().lower()
    target_count = max(3, min(max_words, 7 if diff == "sharp" else 4))
    pool = missed[:32]
    llm_prompt = (
        f"Word Hunt candidate words still unfound on the board: {', '.join(pool)}\n"
        f"Pick up to {target_count} words from ONLY this list for the couch bot rival to submit.\n"
        "Return strict JSON:\n"
        '{"selected_words": ["WORD1", "WORD2"], "quip": "<short playful 1-sentence couch taunt>"}\n'
    )
    raw, model_used = call_local_loaded_json(conn, llm_prompt, temperature=0.3, timeout=30)
    valid_set = set(pool)
    picked: List[str] = []
    seen = set()
    for w in raw.get("selected_words") or []:
        word_up = str(w or "").strip().upper()
        if word_up in valid_set and word_up not in seen:
            seen.add(word_up)
            picked.append(word_up)
        if len(picked) >= target_count:
            break

    if len(picked) < min(3, len(pool)):
        remaining = [w for w in pool if w not in seen]
        need = min(target_count, len(pool)) - len(picked)
        if remaining and need > 0:
            picked.extend(random.sample(remaining, min(need, len(remaining))))

    quip = str(raw.get("quip") or f"Found {len(picked)} on that grid!").strip()
    return picked, quip, model_used
