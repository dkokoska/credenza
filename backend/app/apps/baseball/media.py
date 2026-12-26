from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime, timedelta, timezone
import json
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
import unicodedata

import requests

from ...core.llm import (
    DEFAULT_GEMINI_MODEL,
    _str_list,
    call_gemini_json,
    call_local_loaded_json,
    require_gemini_key,
)
from ...core.url_safety import validate_outbound_url
from ..stocks.news import _parse_pubdate, parse_feed_xml
from ..stocks.youtube import (
    _fetch_transcript_text,
    _fetch_video_oembed,
    extract_video_id,
    parse_youtube_atom,
    resolve_youtube_channel,
)
from .mlb_sync import _HEADERS, normalize_player_name
from .rosters import canonical_team_abbr
from .schema import resolve_draft

CACHE_TTL_SECONDS = 900
_BB_NEWS_CACHE: Dict[str, Any] = {"ts": None, "data": None}
_BB_YT_CACHE: Dict[str, Any] = {"ts": None, "data": None}
_PLAYER_INDEX_CACHE: Dict[str, Any] = {"sig": None, "by_phrase": {}, "by_norm": {}}

_SUFFIX_STRIP_RE = re.compile(r"\s+(?:jr\.?|sr\.?|ii|iii|iv|v)$", re.IGNORECASE)
_TOKEN_RE = re.compile(r"[a-z0-9]+")

_INJURY_KW_RE = re.compile(
    r"\b(?:injured list|il-?7|il-?10|il-?15|il-?60|60-day|15-day|10-day|injury|injured|tommy john|ucl|flexor|oblique|hamstring|shoulder|elbow|lat strain|mri|surgery|shutdown|soreness|sprain|fracture|concussion|suspended|suspension)\b",
    re.IGNORECASE,
)
_CLOSER_KW_RE = re.compile(
    r"\b(?:closer|saves?|bullpen|committee|ninth inning|9th inning|setup|high-leverage|save chance)\b",
    re.IGNORECASE,
)
_PROSPECT_KW_RE = re.compile(
    r"\b(?:prospect|call-?up|called up|promoted|recalled|triple-?a|aaa|minor league|spring training|nri|top 100|debut|stash)\b",
    re.IGNORECASE,
)
_TRANS_KW_RE = re.compile(
    r"\b(?:trade|traded|signed|signing|free agent|dfa|designated for assignment|waivers|claimed|optioned|selected|activated|reinstated|release|released)\b",
    re.IGNORECASE,
)


def invalidate_baseball_news_cache() -> None:
    _BB_NEWS_CACHE["ts"] = None
    _BB_NEWS_CACHE["data"] = None
    _PLAYER_INDEX_CACHE["sig"] = None


def invalidate_baseball_youtube_cache() -> None:
    _BB_YT_CACHE["ts"] = None
    _BB_YT_CACHE["data"] = None
    _PLAYER_INDEX_CACHE["sig"] = None


def _fold_accents(text: str) -> str:
    raw = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(ch for ch in raw if not unicodedata.combining(ch))


def _has_gemini_key(conn: sqlite3.Connection) -> bool:
    try:
        return bool(require_gemini_key(conn))
    except Exception:
        return False


def _detect_topics(text: str, publisher: str = "", category: str = "") -> List[str]:
    topics: List[str] = []
    if _INJURY_KW_RE.search(text):
        topics.append("injury")
    if _CLOSER_KW_RE.search(text):
        topics.append("closer")
    if _PROSPECT_KW_RE.search(text) or "prospect" in category.lower():
        topics.append("prospect")
    if _TRANS_KW_RE.search(text) or "transaction" in publisher.lower() or "transaction" in category.lower():
        topics.append("transaction")
    return topics


def _load_player_matcher(
    conn: sqlite3.Connection,
    draft_id: Optional[int] = None,
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]], Dict[int, str], Dict[int, str]]:
    """Return cached n-gram phrase index + live tag/draft maps in O(1) after first build."""
    draft = resolve_draft(conn, draft_id)
    tags_map = {
        int(r["player_id"]): str(r["tag"] or "")
        for r in conn.execute("SELECT player_id, tag FROM baseball_draft_state WHERE tag != ''").fetchall()
    }
    picks_map = {
        int(r["player_id"]): str(r["status"] or "available")
        for r in conn.execute(
            "SELECT player_id, status FROM baseball_draft_picks WHERE draft_id = ?",
            (draft["id"],),
        ).fetchall()
    }

    db_row = conn.execute("PRAGMA database_list").fetchone()
    db_file = str(db_row[2] if db_row and len(db_row) > 2 else "")
    sig_row = conn.execute(
        "SELECT COUNT(*) AS cnt, COALESCE(MAX(updated_at), '') AS max_u FROM baseball_players"
    ).fetchone()
    sig = (db_file, int(sig_row["cnt"]), str(sig_row["max_u"]))

    if _PLAYER_INDEX_CACHE["sig"] != sig:
        rows = conn.execute(
            """
            SELECT id, name, name_norm, team, primary_pos, roster_status, adp
            FROM baseball_players
            ORDER BY COALESCE(adp, 9999) ASC, id ASC
            """
        ).fetchall()

        by_phrase: Dict[str, Dict[str, Any]] = {}
        by_norm: Dict[str, Dict[str, Any]] = {}

        for r in rows:
            pid = int(r["id"])
            ref = {
                "player_id": pid,
                "name": str(r["name"]),
                "team": canonical_team_abbr(r["team"]),
                "primary_pos": str(r["primary_pos"] or ""),
                "roster_status": str(r["roster_status"] or ""),
            }
            norm_key = str(r["name_norm"] or normalize_player_name(r["name"]))
            if norm_key and norm_key not in by_norm:
                by_norm[norm_key] = ref

            base_folded = _fold_accents(r["name"]).strip()
            stripped = _SUFFIX_STRIP_RE.sub("", base_folded).strip()
            for variant in (base_folded, stripped):
                if len(variant) < 6:
                    continue
                tokens = _TOKEN_RE.findall(variant.lower())
                if 2 <= len(tokens) <= 4:
                    phrase = " ".join(tokens)
                    if phrase not in by_phrase:
                        by_phrase[phrase] = ref

        _PLAYER_INDEX_CACHE["sig"] = sig
        _PLAYER_INDEX_CACHE["by_phrase"] = by_phrase
        _PLAYER_INDEX_CACHE["by_norm"] = by_norm

    return (
        _PLAYER_INDEX_CACHE["by_phrase"],
        _PLAYER_INDEX_CACHE["by_norm"],
        tags_map,
        picks_map,
    )


def _attach_live_draft_context(
    by_norm: Dict[str, Dict[str, Any]],
    tags_map: Dict[int, str],
    picks_map: Dict[int, str],
) -> Dict[str, Dict[str, Any]]:
    return {
        k: {
            **ref,
            "tag": tags_map.get(ref["player_id"], ""),
            "draft_status": picks_map.get(ref["player_id"], "available"),
        }
        for k, ref in by_norm.items()
    }


def tag_items_with_players(
    conn: sqlite3.Connection,
    items: List[Dict[str, Any]],
    draft_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    by_phrase, _, tags_map, picks_map = _load_player_matcher(conn, draft_id=draft_id)
    out: List[Dict[str, Any]] = []
    for item in items:
        copy = dict(item)
        raw_text = f"{copy.get('title') or ''} {copy.get('summary') or copy.get('description') or ''}"
        folded = _fold_accents(raw_text)
        tokens = _TOKEN_RE.findall(folded.lower())
        num_tokens = len(tokens)

        matched: List[Dict[str, Any]] = []
        seen_pids: set[int] = set()
        for i in range(num_tokens - 1):
            for n in (4, 3, 2):
                if i + n > num_tokens:
                    continue
                phrase = " ".join(tokens[i : i + n])
                base_ref = by_phrase.get(phrase)
                if base_ref is not None:
                    pid = base_ref["player_id"]
                    if pid not in seen_pids:
                        seen_pids.add(pid)
                        matched.append(
                            {
                                **base_ref,
                                "tag": tags_map.get(pid, ""),
                                "draft_status": picks_map.get(pid, "available"),
                            }
                        )
                        if len(matched) >= 8:
                            break
            if len(matched) >= 8:
                break

        copy["matched_players"] = matched
        copy["mentions_tagged"] = any(bool(m.get("tag")) for m in matched)
        copy["mentions_my_team"] = any(m.get("draft_status") == "my_team" for m in matched)
        if not copy.get("topics"):
            copy["topics"] = _detect_topics(
                folded,
                publisher=str(copy.get("publisher") or copy.get("channel_name") or ""),
                category=str(copy.get("category") or ""),
            )
        out.append(copy)
    return out


def _fetch_rss_feed(publisher: str, category: str, url: str) -> List[Dict[str, Any]]:
    try:
        safe_url = validate_outbound_url(url)
        resp = requests.get(safe_url, headers=_HEADERS, timeout=(3.0, 4.5))
        resp.encoding = "utf-8"
        if resp.status_code != 200 or not resp.text:
            return []
        items = parse_feed_xml(resp.text, publisher=publisher, category=category)
        for art in items:
            art["url"] = str(art.get("url") or art.get("link") or "")
        return items
    except Exception:
        return []


_FANTASY_TX_KEYWORDS = (
    "injured list",
    "trade",
    "free agent",
    "signed",
    "designated for assignment",
    "recalled",
    "selected",
    "optioned",
    "activated",
    "reinstated",
    "claimed",
    "released",
    "suspended",
    "restricted",
)


def _fetch_mlb_transactions(days: int = 14) -> List[Dict[str, Any]]:
    end_dt = datetime.now(timezone.utc).date()
    start_dt = end_dt - timedelta(days=days)
    url = (
        f"https://statsapi.mlb.com/api/v1/transactions"
        f"?startDate={start_dt.isoformat()}&endDate={end_dt.isoformat()}"
    )
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=(3.0, 4.5))
        if resp.status_code != 200:
            return []
        txs = resp.json().get("transactions") or []
    except Exception:
        return []

    articles: List[Dict[str, Any]] = []
    # Iterate newest first
    for tx in reversed(txs):
        desc = str(tx.get("description") or "").strip()
        type_desc = str(tx.get("typeDesc") or "").strip()
        if not desc:
            continue
        combined_lower = f"{type_desc} {desc}".lower()
        if not any(kw in combined_lower for kw in _FANTASY_TX_KEYWORDS):
            continue
        team_obj = tx.get("toTeam") or tx.get("fromTeam") or {}
        team_name = str(team_obj.get("name") or "").strip()
        person_name = str((tx.get("person") or {}).get("fullName") or "").strip()
        title = desc if len(desc) <= 130 else (f"{person_name} — {type_desc}" if person_name and type_desc else desc[:127] + "...")
        raw_date = str(tx.get("date") or tx.get("effectiveDate") or "").strip()
        pub_iso = _parse_pubdate(raw_date)
        if not pub_iso and raw_date:
            try:
                pub_iso = datetime.fromisoformat(raw_date).replace(tzinfo=timezone.utc).isoformat()
            except Exception:
                pub_iso = None

        articles.append(
            {
                "title": title,
                "url": "https://www.mlb.com/transactions",
                "publisher": "MLB Transactions",
                "category": "Official Wire",
                "published_at": pub_iso,
                "summary": f"{team_name}: {desc}" if team_name and team_name not in desc else desc,
                "tickers": [],
            }
        )
        if len(articles) >= 40:
            break
    return articles


def list_news_feeds(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, publisher, category, url, enabled, added_at FROM baseball_news_feeds ORDER BY id ASC"
    ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "publisher": str(r["publisher"]),
            "category": str(r["category"]),
            "url": str(r["url"]),
            "enabled": bool(r["enabled"]),
            "added_at": str(r["added_at"]),
        }
        for r in rows
    ]


def add_news_feed(
    conn: sqlite3.Connection,
    *,
    publisher: str,
    url: str,
    category: str = "Fantasy",
) -> Dict[str, Any]:
    clean_url = validate_outbound_url(url)
    clean_pub = (publisher or "").strip()
    clean_cat = (category or "").strip() or "Fantasy"
    if not clean_pub:
        raise ValueError("Publisher name is required.")

    now_iso = datetime.now(timezone.utc).isoformat()
    try:
        cur = conn.execute(
            """
            INSERT INTO baseball_news_feeds (publisher, category, url, enabled, added_at)
            VALUES (?, ?, ?, 1, ?)
            """,
            (clean_pub, clean_cat, clean_url, now_iso),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        raise ValueError("This RSS feed URL is already configured.")

    invalidate_baseball_news_cache()
    row = conn.execute("SELECT * FROM baseball_news_feeds WHERE id = ?", (int(cur.lastrowid),)).fetchone()
    return {
        "id": int(row["id"]),
        "publisher": str(row["publisher"]),
        "category": str(row["category"]),
        "url": str(row["url"]),
        "enabled": bool(row["enabled"]),
        "added_at": str(row["added_at"]),
    }


def delete_news_feed(conn: sqlite3.Connection, feed_id: int) -> None:
    cur = conn.execute("DELETE FROM baseball_news_feeds WHERE id = ?", (feed_id,))
    conn.commit()
    if cur.rowcount == 0:
        raise LookupError(f"News feed {feed_id} not found.")
    invalidate_baseball_news_cache()


def get_baseball_news(
    conn: sqlite3.Connection,
    *,
    draft_id: Optional[int] = None,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    feeds = [f for f in list_news_feeds(conn) if f["enabled"]]
    has_gemini_key = _has_gemini_key(conn)
    now = datetime.now(timezone.utc)

    raw_articles: Optional[List[Dict[str, Any]]] = None
    updated_at = now.isoformat()

    if (
        not force_refresh
        and _BB_NEWS_CACHE["data"] is not None
        and _BB_NEWS_CACHE["ts"] is not None
        and (now - _BB_NEWS_CACHE["ts"]).total_seconds() < CACHE_TTL_SECONDS
    ):
        raw_articles = _BB_NEWS_CACHE["data"]["articles"]
        updated_at = _BB_NEWS_CACHE["data"]["updated_at"]

    if raw_articles is None and not force_refresh:
        snap_row = conn.execute(
            "SELECT payload_json, created_at FROM baseball_ai_cache WHERE cache_key = 'media_news_snapshot'"
        ).fetchone()
        if snap_row:
            try:
                created_dt = datetime.fromisoformat(str(snap_row["created_at"]).replace("Z", "+00:00"))
                if created_dt.tzinfo is None:
                    created_dt = created_dt.replace(tzinfo=timezone.utc)
                if (now - created_dt).total_seconds() < CACHE_TTL_SECONDS:
                    snap_payload = json.loads(snap_row["payload_json"])
                    if isinstance(snap_payload.get("articles"), list):
                        raw_articles = snap_payload["articles"]
                        updated_at = str(snap_payload.get("updated_at") or snap_row["created_at"])
                        _BB_NEWS_CACHE["ts"] = created_dt
                        _BB_NEWS_CACHE["data"] = {
                            "articles": raw_articles,
                            "updated_at": updated_at,
                        }
            except Exception:
                pass

    if raw_articles is None:
        collected: List[Dict[str, Any]] = []
        pool = ThreadPoolExecutor(max_workers=12)
        try:
            futs = [pool.submit(_fetch_rss_feed, f["publisher"], f["category"], f["url"]) for f in feeds]
            futs.append(pool.submit(_fetch_mlb_transactions, 14))
            done, _pending = wait(futs, timeout=5.0)
            for fut in done:
                try:
                    collected.extend(fut.result())
                except Exception:
                    pass
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

        seen: set[str] = set()
        unique: List[Dict[str, Any]] = []
        for art in collected:
            title_val = str(art.get("title") or "").strip()
            pub_val = str(art.get("publisher") or "").strip()
            dedup_key = f"{title_val.lower()}|{pub_val.lower()}"
            if not title_val or dedup_key in seen:
                continue
            seen.add(dedup_key)
            art_copy = dict(art)
            art_copy["title"] = title_val
            art_copy["publisher"] = pub_val
            art_copy["category"] = str(art.get("category") or "Fantasy")
            art_copy["url"] = str(art.get("url") or art.get("link") or "")
            unique.append(art_copy)

        unique.sort(key=lambda a: a.get("published_at") or "", reverse=True)
        raw_articles = unique[:180]
        updated_at = now.isoformat()
        _BB_NEWS_CACHE["ts"] = now
        _BB_NEWS_CACHE["data"] = {
            "articles": raw_articles,
            "updated_at": updated_at,
        }
        try:
            conn.execute(
                """
                INSERT INTO baseball_ai_cache (cache_key, payload_json, model_used, created_at)
                VALUES ('media_news_snapshot', ?, 'rss_cache', ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    created_at = excluded.created_at
                """,
                (json.dumps({"articles": raw_articles, "updated_at": updated_at}), updated_at),
            )
            conn.commit()
        except Exception:
            pass

    tagged = tag_items_with_players(conn, raw_articles, draft_id=draft_id)
    categories = sorted({str(a.get("category") or "Fantasy") for a in tagged})
    publishers = sorted({str(a.get("publisher") or "") for a in tagged if a.get("publisher")})

    return {
        "articles": tagged,
        "feeds": list_news_feeds(conn),
        "categories": categories,
        "publishers": publishers,
        "updated_at": updated_at,
        "has_gemini_key": has_gemini_key,
    }


def get_player_news(
    conn: sqlite3.Connection,
    player_id: int,
    limit: int = 8,
) -> List[Dict[str, Any]]:
    row = conn.execute("SELECT name FROM baseball_players WHERE id = ?", (player_id,)).fetchone()
    if not row:
        return []
    folded_target = _fold_accents(row["name"]).lower().strip()
    stripped_target = _SUFFIX_STRIP_RE.sub("", folded_target).strip()

    try:
        news_res = get_baseball_news(conn, force_refresh=False)
        articles = news_res.get("articles") or []
    except Exception:
        return []

    matched: List[Dict[str, Any]] = []
    for art in articles:
        mp_ids = {int(m["player_id"]) for m in (art.get("matched_players") or [])}
        if player_id in mp_ids:
            matched.append(art)
        else:
            blob = _fold_accents(f"{art.get('title') or ''} {art.get('summary') or ''}").lower()
            if (folded_target and folded_target in blob) or (
                len(stripped_target) >= 6 and stripped_target in blob
            ):
                matched.append(art)
        if len(matched) >= limit:
            break
    return matched


def generate_baseball_news_digest(
    conn: sqlite3.Connection,
    *,
    draft_id: Optional[int] = None,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    draft = resolve_draft(conn, draft_id)
    cache_key = f"news_digest:{draft['id']}"
    now = datetime.now(timezone.utc)

    if not force_refresh:
        cached_row = conn.execute(
            "SELECT payload_json, created_at FROM baseball_ai_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
        if cached_row:
            try:
                created_dt = datetime.fromisoformat(str(cached_row["created_at"]).replace("Z", "+00:00"))
                if created_dt.tzinfo is None:
                    created_dt = created_dt.replace(tzinfo=timezone.utc)
                if (now - created_dt).total_seconds() < 1800:
                    payload = json.loads(cached_row["payload_json"])
                    payload["cached"] = True
                    return payload
            except Exception:
                pass

    api_key = require_gemini_key(conn)
    news_res = get_baseball_news(conn, draft_id=draft["id"], force_refresh=False)
    articles = news_res.get("articles") or []

    # Prioritize headlines touching My Team, Scratch Pad, injuries, or closer moves
    def _prio(a: Dict[str, Any]) -> Tuple[int, str]:
        score = 0
        if a.get("mentions_my_team"):
            score += 4
        if a.get("mentions_tagged"):
            score += 3
        topics = set(a.get("topics") or [])
        if "injury" in topics:
            score += 2
        if "closer" in topics:
            score += 2
        return (score, str(a.get("published_at") or ""))

    ranked = sorted(articles, key=_prio, reverse=True)[:45]
    digest_inputs = [
        {
            "publisher": a.get("publisher"),
            "title": a.get("title"),
            "summary": (a.get("summary") or "")[:220],
            "topics": a.get("topics") or [],
            "players": [
                {
                    "name": mp["name"],
                    "tag": mp.get("tag") or "",
                    "draft_status": mp.get("draft_status") or "available",
                }
                for mp in (a.get("matched_players") or [])
            ],
        }
        for a in ranked
    ]

    prompt = (
        "You are an expert NFBC Draft Champions (15-team, 50-round, no-FAAB) fantasy baseball news editor.\n"
        "Synthesize the headlines below into a sharp, actionable draft-room wire briefing.\n"
        "Return strict JSON matching:\n"
        "{\n"
        '  "headline": "Concise 8-14 word lead headline summarizing today\'s biggest fantasy baseball takeaways",\n'
        '  "injury_alerts": ["Up to 5 concise bullets on IL moves, surgeries, or playing-time hits"],\n'
        '  "role_and_closer_shifts": ["Up to 5 concise bullets on closer battles, committees, rotation spots, or lineup changes"],\n'
        '  "breakout_and_stash_buzz": ["Up to 5 concise bullets on prospects, bat-speed/velo gains, or late-round DC stashes"],\n'
        '  "my_players_watch": ["Up to 5 concise bullets on players tagged in Scratch Pad (tag != \'\') or drafted on my_team, or general priority targets if none"]\n'
        "}\n\n"
        f"HEADLINES:\n{json.dumps(digest_inputs, default=str)[:11000]}"
    )

    raw = call_gemini_json(api_key, prompt, temperature=0.2, timeout=45)
    now_iso = now.isoformat()
    payload = {
        "headline": str(raw.get("headline") or "Fantasy Baseball Wire & Role Digest"),
        "injury_alerts": _str_list(raw.get("injury_alerts"), limit=5),
        "role_and_closer_shifts": _str_list(raw.get("role_and_closer_shifts"), limit=5),
        "breakout_and_stash_buzz": _str_list(raw.get("breakout_and_stash_buzz"), limit=5),
        "my_players_watch": _str_list(raw.get("my_players_watch"), limit=5),
        "model_used": DEFAULT_GEMINI_MODEL,
        "cached": False,
        "generated_at": now_iso,
    }

    conn.execute(
        """
        INSERT INTO baseball_ai_cache (cache_key, payload_json, model_used, created_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json = excluded.payload_json,
            model_used = excluded.model_used,
            created_at = excluded.created_at
        """,
        (cache_key, json.dumps(payload), DEFAULT_GEMINI_MODEL, now_iso),
    )
    conn.commit()
    return payload


LOCAL_BADGES_CACHE_KEY = "local_player_badges"
_LOCAL_BADGES_TTL_SECONDS = 1800
_VALID_BADGE_TYPES = {
    "Injury Risk",
    "Closer Committee",
    "Role Change",
    "Pitch-Mix / Velo",
    "Call-Up Watch",
    "Lineup Boost",
}


def get_cached_local_player_badges(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        "SELECT payload_json FROM baseball_ai_cache WHERE cache_key = ?",
        (LOCAL_BADGES_CACHE_KEY,),
    ).fetchone()
    if not row:
        return None
    try:
        payload = json.loads(row["payload_json"])
        if isinstance(payload, dict):
            payload["cached"] = True
            return payload
    except Exception:
        pass
    return None


def run_local_player_badge_tagger(
    conn: sqlite3.Connection,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """Tag fantasy baseball player-pool news locally for injury, closer, role, and pitch-mix alerts."""
    if not force_refresh:
        cached = get_cached_local_player_badges(conn)
        if cached and cached.get("generated_at"):
            try:
                gen_dt = datetime.fromisoformat(str(cached["generated_at"]).replace("Z", "+00:00"))
                if (datetime.now(timezone.utc) - gen_dt).total_seconds() < _LOCAL_BADGES_TTL_SECONDS:
                    return cached
            except Exception:
                pass

    news_res = get_baseball_news(conn, force_refresh=False)
    articles = news_res.get("articles") or []
    prioritized = sorted(
        articles,
        key=lambda a: (1 if a.get("matched_players") else 0, str(a.get("published_at") or "")),
        reverse=True,
    )[:35]

    player_lookup: Dict[str, Tuple[int, str, str]] = {}
    for art in prioritized:
        for mp in art.get("matched_players") or []:
            pname = str(mp.get("name") or "").strip()
            pid = mp.get("player_id")
            if pname and pid is not None:
                player_lookup[normalize_player_name(pname)] = (int(pid), pname, str(mp.get("team") or ""))

    if len(player_lookup) < 20:
        for pr in conn.execute("SELECT id, name, team FROM baseball_players LIMIT 1500").fetchall():
            norm = normalize_player_name(pr["name"])
            if norm not in player_lookup:
                player_lookup[norm] = (int(pr["id"]), str(pr["name"]), str(pr["team"] or ""))

    article_inputs = [
        {
            "title": a.get("title"),
            "summary": (a.get("summary") or "")[:200],
            "topics": a.get("topics") or [],
            "players": [mp.get("name") for mp in (a.get("matched_players") or [])],
        }
        for a in prioritized
    ]

    prompt = (
        "You are an NFBC Draft Champions scout scanning baseball news locally.\n"
        "Extract up to 20 concrete player badges for injury risks, closer committees, role changes, velocity/pitch-mix gains, "
        "prospect call-ups, or lineup boosts.\n\n"
        f"Articles ({len(article_inputs)}):\n{json.dumps(article_inputs, default=str)[:9500]}\n\n"
        "Return a valid JSON object with this exact key:\n"
        '- "badges": array of player alerts:\n'
        '  {"player_name": "<Exact Player Name>", '
        '"tag_type": "Injury Risk|Closer Committee|Role Change|Pitch-Mix / Velo|Call-Up Watch|Lineup Boost", '
        '"severity": "high|medium|positive", "note": "concise 1-sentence reason", "source_title": "headline"}\n'
    )

    parsed, model_used = call_local_loaded_json(conn, prompt, temperature=0.15, timeout=180)

    badges: List[Dict[str, Any]] = []
    seen_names: set[str] = set()
    raw_badges = parsed.get("badges") or []
    if isinstance(raw_badges, list):
        for item in raw_badges[:20]:
            if not isinstance(item, dict):
                continue
            pname = str(item.get("player_name") or "").strip()
            if not pname:
                continue
            norm = normalize_player_name(pname)
            if norm in seen_names:
                continue
            seen_names.add(norm)
            matched = player_lookup.get(norm)
            tag_raw = str(item.get("tag_type") or "Role Change").strip()
            tag_type = tag_raw if tag_raw in _VALID_BADGE_TYPES else "Role Change"
            sev_raw = str(item.get("severity") or "medium").strip().lower()
            severity = sev_raw if sev_raw in ("high", "medium", "positive") else "medium"
            badges.append(
                {
                    "player_id": matched[0] if matched else None,
                    "player_name": matched[1] if matched else pname,
                    "team": matched[2] if matched else str(item.get("team") or ""),
                    "tag_type": tag_type,
                    "severity": severity,
                    "note": str(item.get("note") or "").strip(),
                    "source_title": str(item.get("source_title") or "").strip(),
                }
            )

    now_iso = datetime.now(timezone.utc).isoformat()
    payload = {
        "badges": badges,
        "articles_scanned": len(prioritized),
        "model_used": model_used,
        "generated_at": now_iso,
        "cached": False,
    }
    conn.execute(
        """
        INSERT INTO baseball_ai_cache (cache_key, payload_json, model_used, created_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json = excluded.payload_json,
            model_used = excluded.model_used,
            created_at = excluded.created_at
        """,
        (LOCAL_BADGES_CACHE_KEY, json.dumps(payload), model_used, now_iso),
    )
    conn.commit()
    return payload


# ---------------- YouTube Channels & Video Transcript Analyzer ----------------

_CANONICAL_CHANNEL_RE = re.compile(
    r'https?://(?:www\.)?youtube\.com/channel/(UC[A-Za-z0-9_-]{20,})',
    re.IGNORECASE,
)


def list_baseball_youtube_channels(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT channel_id, name, handle, category, added_at FROM baseball_youtube_channels ORDER BY added_at ASC, name ASC"
    ).fetchall()
    return [
        {
            "channel_id": str(r["channel_id"]),
            "name": str(r["name"] or ""),
            "handle": str(r["handle"] or ""),
            "category": str(r["category"] or "Strategy & Analysis"),
            "added_at": str(r["added_at"] or ""),
        }
        for r in rows
    ]


def _resolve_handle_with_fallback(raw: str) -> Optional[Tuple[str, str, Optional[str]]]:
    try:
        return resolve_youtube_channel(raw)
    except Exception:
        try:
            handle = raw if raw.startswith("@") else f"@{raw}"
            resp = requests.get(f"https://www.youtube.com/{handle}", headers=_HEADERS, timeout=(3.0, 4.5))
            resp.encoding = "utf-8"
            if resp.status_code == 200 and resp.text:
                m = _CANONICAL_CHANNEL_RE.search(resp.text)
                if m:
                    return m.group(1), handle, handle
        except Exception:
            pass
        return None


def _ensure_resolved_channels(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    channels = list_baseball_youtube_channels(conn)
    pending = [c for c in channels if str(c["channel_id"]).startswith("pending:")]
    if not pending:
        return channels

    def _resolve_one(ch: Dict[str, Any]) -> Tuple[str, Optional[Tuple[str, str, Optional[str]]]]:
        raw = str(ch.get("handle") or ch["channel_id"].split(":", 1)[1]).strip()
        return ch["channel_id"], _resolve_handle_with_fallback(raw)

    results: List[Tuple[str, Optional[Tuple[str, str, Optional[str]]]]] = []
    pool = ThreadPoolExecutor(max_workers=8)
    try:
        futs = [pool.submit(_resolve_one, ch) for ch in pending]
        done, _pending = wait(futs, timeout=5.0)
        for fut in done:
            try:
                results.append(fut.result())
            except Exception:
                pass
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    updated_any = False
    for old_id, resolved in results:
        if not resolved:
            continue
        real_cid, resolved_name, resolved_handle = resolved
        try:
            conn.execute(
                """
                UPDATE baseball_youtube_channels
                SET channel_id = ?,
                    name = COALESCE(NULLIF(name, ''), ?),
                    handle = COALESCE(NULLIF(handle, ''), ?)
                WHERE channel_id = ?
                """,
                (real_cid, resolved_name, resolved_handle or "", old_id),
            )
            updated_any = True
        except sqlite3.IntegrityError:
            conn.execute("DELETE FROM baseball_youtube_channels WHERE channel_id = ?", (old_id,))
            updated_any = True

    if updated_any:
        conn.commit()
    return list_baseball_youtube_channels(conn)


def add_baseball_youtube_channel(
    conn: sqlite3.Connection,
    raw_input: str,
    category: str = "Strategy & Analysis",
) -> Dict[str, Any]:
    cid, name, handle = resolve_youtube_channel(raw_input)
    cat = (category or "").strip() or "Strategy & Analysis"
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO baseball_youtube_channels (channel_id, name, handle, category, added_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(channel_id) DO UPDATE SET
            name = excluded.name,
            handle = COALESCE(NULLIF(excluded.handle, ''), baseball_youtube_channels.handle),
            category = excluded.category
        """,
        (cid, name, handle or "", cat, now_iso),
    )
    conn.commit()
    invalidate_baseball_youtube_cache()
    row = conn.execute("SELECT * FROM baseball_youtube_channels WHERE channel_id = ?", (cid,)).fetchone()
    return dict(row)


def delete_baseball_youtube_channel(conn: sqlite3.Connection, channel_id: str) -> None:
    cur = conn.execute("DELETE FROM baseball_youtube_channels WHERE channel_id = ?", (channel_id,))
    conn.commit()
    if cur.rowcount == 0:
        raise LookupError(f"YouTube channel '{channel_id}' not found.")
    invalidate_baseball_youtube_cache()


def _fetch_bb_channel_videos(ch: Dict[str, Any]) -> List[Dict[str, Any]]:
    cid = str(ch["channel_id"])
    if cid.startswith("pending:"):
        return []
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=(3.0, 4.5))
        resp.encoding = "utf-8"
        if resp.status_code != 200 or not resp.text:
            return []
        return parse_youtube_atom(
            resp.text,
            channel_id=cid,
            channel_name=ch["name"],
            category=ch.get("category") or "Strategy & Analysis",
        )
    except Exception:
        return []


def _link_mentions_to_players(
    mentions: List[Dict[str, Any]],
    by_norm: Dict[str, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for m in mentions:
        name = str(m.get("name") or "").strip()
        if not name:
            continue
        verdict = str(m.get("verdict") or "Watch").strip().title()
        if verdict not in ("Target", "Sleeper", "Fade", "Injury", "Watch"):
            verdict = "Watch"
        note = str(m.get("note") or "").strip()
        norm = normalize_player_name(name)
        ref = by_norm.get(norm)
        out.append(
            {
                "name": ref["name"] if ref else name,
                "verdict": verdict,
                "note": note,
                "player_id": ref["player_id"] if ref else None,
                "team": ref["team"] if ref else "",
                "primary_pos": ref["primary_pos"] if ref else "",
                "tag": ref["tag"] if ref else "",
            }
        )
    return out


def _row_to_bb_analysis(
    row: sqlite3.Row,
    by_norm: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    def _loads_list(raw: Optional[str]) -> List[Any]:
        if not raw:
            return []
        try:
            val = json.loads(raw)
            return val if isinstance(val, list) else []
        except Exception:
            return []

    raw_mentions = _loads_list(row["player_mentions_json"])
    linked_mentions = _link_mentions_to_players(
        [m for m in raw_mentions if isinstance(m, dict)],
        by_norm,
    )
    return {
        "video_id": str(row["video_id"]),
        "title": str(row["title"]),
        "channel_name": str(row["channel_name"] or ""),
        "published_at": row["published_at"],
        "thumbnail_url": str(row["thumbnail_url"] or ""),
        "video_url": str(row["video_url"] or ""),
        "summary": str(row["summary"] or ""),
        "takeaways": [str(x) for x in _loads_list(row["takeaways_json"])],
        "player_mentions": linked_mentions,
        "injury_role_alerts": [str(x) for x in _loads_list(row["injury_role_alerts_json"])],
        "transcript_excerpt": row["transcript_excerpt"],
        "model_used": row["model_used"],
        "analyzed_at": str(row["analyzed_at"]),
    }


def get_baseball_youtube_feed(
    conn: sqlite3.Connection,
    *,
    draft_id: Optional[int] = None,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    channels = _ensure_resolved_channels(conn)
    has_gemini_key = _has_gemini_key(conn)
    _, raw_by_norm, tags_map, picks_map = _load_player_matcher(conn, draft_id=draft_id)
    by_norm = _attach_live_draft_context(raw_by_norm, tags_map, picks_map)

    analyses_rows = conn.execute("SELECT * FROM baseball_youtube_analyses").fetchall()
    analyses_map = {
        str(r["video_id"]): _row_to_bb_analysis(r, by_norm)
        for r in analyses_rows
    }

    now = datetime.now(timezone.utc)
    raw_videos: Optional[List[Dict[str, Any]]] = None
    updated_at = now.isoformat()

    if (
        not force_refresh
        and _BB_YT_CACHE["data"] is not None
        and _BB_YT_CACHE["ts"] is not None
        and (now - _BB_YT_CACHE["ts"]).total_seconds() < CACHE_TTL_SECONDS
    ):
        raw_videos = _BB_YT_CACHE["data"]["videos"]
        updated_at = _BB_YT_CACHE["data"]["updated_at"]
    else:
        collected: List[Dict[str, Any]] = []
        pool = ThreadPoolExecutor(max_workers=10)
        try:
            futs = [pool.submit(_fetch_bb_channel_videos, ch) for ch in channels]
            done, _pending = wait(futs, timeout=6.0)
            for fut in done:
                try:
                    collected.extend(fut.result())
                except Exception:
                    pass
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

        seen: set[str] = set()
        unique: List[Dict[str, Any]] = []
        for vid in collected:
            if vid["video_id"] in seen:
                continue
            seen.add(vid["video_id"])
            unique.append(vid)

        unique.sort(key=lambda v: v.get("published_at") or "", reverse=True)
        raw_videos = unique[:80]
        updated_at = now.isoformat()
        _BB_YT_CACHE["ts"] = now
        _BB_YT_CACHE["data"] = {
            "videos": raw_videos,
            "updated_at": updated_at,
        }

    tagged = tag_items_with_players(conn, raw_videos, draft_id=draft_id)
    for v in tagged:
        vid_id = str(v.get("video_id") or "")
        v["video_id"] = vid_id
        v["channel_id"] = str(v.get("channel_id") or "")
        v["channel_name"] = str(v.get("channel_name") or "YouTube")
        v["category"] = str(v.get("category") or "Strategy & Analysis")
        v["thumbnail_url"] = str(v.get("thumbnail_url") or f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg")
        v["video_url"] = str(v.get("video_url") or v.get("link") or f"https://www.youtube.com/watch?v={vid_id}")
        v["analysis"] = analyses_map.get(vid_id)

    return {
        "channels": channels,
        "videos": tagged,
        "updated_at": updated_at,
        "has_gemini_key": has_gemini_key,
    }


def _call_gemini_bb_video_analysis(
    api_key: str,
    title: str,
    channel_name: str,
    transcript: str,
) -> Dict[str, Any]:
    clipped = transcript[:28000]
    prompt = (
        "You are an expert NFBC Draft Champions (15-team, 50-round Roto) fantasy baseball analyst.\n"
        "Extract actionable player evaluations, breakouts, closer/role news, and injury risks from this YouTube transcript.\n"
        f"Title: {title}\n"
        f"Channel: {channel_name}\n\n"
        "Respond strictly with valid JSON matching:\n"
        "{\n"
        '  "summary": "2-3 sentence summary of the video\'s core draft/fantasy baseball takeaways",\n'
        '  "takeaways": ["3-5 crisp bullet strings covering strategy, Statcast/pitch-mix trends, or draft tiers"],\n'
        '  "injury_role_alerts": ["0-4 concise bullets about IL updates, closer changes, or playing-time battles"],\n'
        '  "player_mentions": [\n'
        '    {"name": "Exact Player Name", "verdict": "Target" | "Sleeper" | "Fade" | "Injury" | "Watch", "note": "Concise 1-sentence reason"}\n'
        "  ]\n"
        "}\n"
        "Include up to 12 most notable players discussed.\n\n"
        f"Transcript:\n{clipped}"
    )
    raw = call_gemini_json(api_key, prompt, temperature=0.2, timeout=45)
    raw_mentions = raw.get("player_mentions")
    clean_mentions: List[Dict[str, str]] = []
    if isinstance(raw_mentions, list):
        for item in raw_mentions[:12]:
            if isinstance(item, dict) and str(item.get("name") or "").strip():
                verdict = str(item.get("verdict") or "Watch").strip().title()
                if verdict not in ("Target", "Sleeper", "Fade", "Injury", "Watch"):
                    verdict = "Watch"
                clean_mentions.append(
                    {
                        "name": str(item["name"]).strip(),
                        "verdict": verdict,
                        "note": str(item.get("note") or "").strip(),
                    }
                )
    return {
        "summary": str(raw.get("summary") or "").strip(),
        "takeaways": _str_list(raw.get("takeaways"), limit=5),
        "injury_role_alerts": _str_list(raw.get("injury_role_alerts"), limit=5),
        "player_mentions": clean_mentions,
    }


def analyze_baseball_youtube_video(
    conn: sqlite3.Connection,
    url_or_id: str,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    video_id = extract_video_id(url_or_id)
    if not video_id:
        raise ValueError(f"Invalid YouTube URL or video ID: '{url_or_id}'")

    _, raw_by_norm, tags_map, picks_map = _load_player_matcher(conn)
    by_norm = _attach_live_draft_context(raw_by_norm, tags_map, picks_map)

    if not force_refresh:
        existing = conn.execute(
            "SELECT * FROM baseball_youtube_analyses WHERE video_id = ?",
            (video_id,),
        ).fetchone()
        if existing:
            return _row_to_bb_analysis(existing, by_norm)

    meta: Dict[str, Any] = {}
    cached = _BB_YT_CACHE.get("data")
    if cached:
        for v in cached.get("videos", []):
            if v.get("video_id") == video_id:
                meta = v
                break
    if not meta:
        meta = _fetch_video_oembed(video_id)

    title = str(meta.get("title") or f"YouTube Video {video_id}")
    channel_name = str(meta.get("channel_name") or "YouTube")
    published_at = meta.get("published_at")
    thumbnail_url = str(meta.get("thumbnail_url") or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg")
    video_url = str(meta.get("video_url") or f"https://www.youtube.com/watch?v={video_id}")

    try:
        transcript = _fetch_transcript_text(video_id)
    except Exception as exc:
        raise ValueError(f"Could not fetch captions/transcript for {video_id}: {exc}")

    excerpt = transcript[:1200] + ("..." if len(transcript) > 1200 else "")
    fallback_tagged = tag_items_with_players(
        conn,
        [{"title": title, "summary": transcript[:10000]}],
    )[0]
    fallback_mentions = [
        {
            "name": mp["name"],
            "verdict": "Watch",
            "note": "Detected in video transcript",
            "player_id": mp["player_id"],
            "team": mp["team"],
            "primary_pos": mp["primary_pos"],
            "tag": mp["tag"],
        }
        for mp in (fallback_tagged.get("matched_players") or [])
    ]

    now_iso = datetime.now(timezone.utc).isoformat()
    if not _has_gemini_key(conn):
        return {
            "video_id": video_id,
            "title": title,
            "channel_name": channel_name,
            "published_at": published_at,
            "thumbnail_url": thumbnail_url,
            "video_url": video_url,
            "summary": "Add your Gemini API key in System Settings to generate AI draft takeaways and player verdicts from this transcript.",
            "takeaways": [],
            "player_mentions": fallback_mentions,
            "injury_role_alerts": [],
            "transcript_excerpt": excerpt,
            "model_used": "transcript-only",
            "analyzed_at": now_iso,
        }

    api_key = require_gemini_key(conn)
    ai_res = _call_gemini_bb_video_analysis(api_key, title, channel_name, transcript)
    linked_mentions = _link_mentions_to_players(ai_res["player_mentions"], by_norm)
    seen_mention_pids = {m["player_id"] for m in linked_mentions if m.get("player_id")}
    for fm in fallback_mentions:
        if fm["player_id"] not in seen_mention_pids and len(linked_mentions) < 12:
            linked_mentions.append(fm)

    conn.execute(
        """
        INSERT INTO baseball_youtube_analyses (
            video_id, title, channel_name, published_at, thumbnail_url, video_url,
            summary, takeaways_json, player_mentions_json, injury_role_alerts_json,
            transcript_excerpt, model_used, analyzed_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(video_id) DO UPDATE SET
            title = excluded.title,
            channel_name = excluded.channel_name,
            published_at = COALESCE(excluded.published_at, baseball_youtube_analyses.published_at),
            thumbnail_url = excluded.thumbnail_url,
            video_url = excluded.video_url,
            summary = excluded.summary,
            takeaways_json = excluded.takeaways_json,
            player_mentions_json = excluded.player_mentions_json,
            injury_role_alerts_json = excluded.injury_role_alerts_json,
            transcript_excerpt = excluded.transcript_excerpt,
            model_used = excluded.model_used,
            analyzed_at = excluded.analyzed_at
        """,
        (
            video_id,
            title,
            channel_name,
            published_at,
            thumbnail_url,
            video_url,
            ai_res["summary"],
            json.dumps(ai_res["takeaways"]),
            json.dumps(linked_mentions),
            json.dumps(ai_res["injury_role_alerts"]),
            excerpt,
            DEFAULT_GEMINI_MODEL,
            now_iso,
        ),
    )
    conn.commit()
    saved = conn.execute("SELECT * FROM baseball_youtube_analyses WHERE video_id = ?", (video_id,)).fetchone()
    return _row_to_bb_analysis(saved, by_norm)
