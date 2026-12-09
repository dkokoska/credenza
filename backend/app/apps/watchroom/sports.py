from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import requests

ESPN_SITE_BASE = "https://site.api.espn.com/apis/site/v2/sports"
ESPN_WEB_BASE = "https://site.web.api.espn.com/apis/site/v2/sports"
ESPN_HEADERS = {"User-Agent": "WatchRoom/1.0"}

SCOREBOARD_TTL_SEC = 90
SCHEDULE_TTL_SEC = 900
TEAMS_TTL_SEC = 43200
GAMECENTER_TTL_SEC = 45

SERVICE_LIVE_WEB_URLS: Dict[str, str] = {
    "espn": "https://www.espn.com/watch/",
    "foxone": "https://www.fox.com/live/",
    "peacock": "https://www.peacocktv.com/watch/home",
    "paramount": "https://www.paramountplus.com/live-tv/",
    "max": "https://play.max.com/sports",
    "prime": "https://www.amazon.com/gp/video/storefront",
    "appletv": "https://tv.apple.com/",
    "netflix": "https://www.netflix.com/",
    "hulu": "https://www.hulu.com/",
    "disney": "https://www.disneyplus.com/",
    "youtube": "https://www.youtube.com/",
    "discovery": "https://www.discoveryplus.com/",
}

_SPORTS_CACHE_LOCK = threading.Lock()
_SPORTS_CACHE_MAX_ENTRIES = 256
_SPORTS_CACHE: Dict[str, Tuple[float, Any]] = {}

SPORTS_LEAGUES: List[Dict[str, Any]] = [
    {
        "id": "nhl",
        "name": "NHL",
        "short_name": "NHL",
        "sport": "hockey",
        "espn_path": "hockey/nhl",
        "mode": "team",
        "scoreboard_params": {"limit": "100"},
    },
    {
        "id": "mlb",
        "name": "MLB",
        "short_name": "MLB",
        "sport": "baseball",
        "espn_path": "baseball/mlb",
        "mode": "team",
        "scoreboard_params": {"limit": "100"},
    },
    {
        "id": "ncaafb",
        "name": "NCAA Football",
        "short_name": "NCAA FB",
        "sport": "football",
        "espn_path": "football/college-football",
        "mode": "team",
        "scoreboard_params": {"groups": "80", "limit": "200"},
    },
    {
        "id": "ncaabb",
        "name": "NCAA Basketball",
        "short_name": "NCAA BB",
        "sport": "basketball",
        "espn_path": "basketball/mens-college-basketball",
        "mode": "team",
        "scoreboard_params": {"groups": "50", "limit": "200"},
    },
    {
        "id": "nfl",
        "name": "NFL",
        "short_name": "NFL",
        "sport": "football",
        "espn_path": "football/nfl",
        "mode": "team",
        "scoreboard_params": {"limit": "100"},
    },
    {
        "id": "usmnt",
        "name": "USMNT",
        "short_name": "USMNT",
        "sport": "soccer",
        "espn_path": "soccer/all",
        "mode": "national",
        "team_id": "660",
        "team_name": "USMNT (United States)",
        "team_abbr": "USA",
        "logo_url": "https://a.espncdn.com/i/teamlogos/countries/500/usa.png",
        "scoreboard_params": {},
    },
    {
        "id": "uswnt",
        "name": "USWNT",
        "short_name": "USWNT",
        "sport": "soccer",
        "espn_path": "soccer/all",
        "mode": "national",
        "team_id": "2765",
        "team_name": "USWNT (United States)",
        "team_abbr": "USA",
        "logo_url": "https://a.espncdn.com/i/teamlogos/countries/500/usa.png",
        "scoreboard_params": {},
    },
    {
        "id": "indycar",
        "name": "IndyCar Series",
        "short_name": "IndyCar",
        "sport": "racing",
        "espn_path": "racing/irl",
        "mode": "racing",
        "team_id": "indycar",
        "team_name": "NTT INDYCAR SERIES",
        "team_abbr": "INDY",
        "logo_url": None,
        "scoreboard_params": {},
    },
]

LEAGUE_BY_ID: Dict[str, Dict[str, Any]] = {lg["id"]: lg for lg in SPORTS_LEAGUES}

_BROADCAST_SERVICE_RULES: List[Tuple[str, List[str]]] = [
    ("espn+", ["espn", "hulu"]),
    ("espnews", ["espn"]),
    ("espn2", ["espn"]),
    ("espnu", ["espn"]),
    ("sec network", ["espn"]),
    ("acc network", ["espn"]),
    ("espn", ["espn"]),
    ("abc", ["espn"]),
    ("fox deportes", ["foxone"]),
    ("fox one", ["foxone"]),
    ("big ten network", ["foxone"]),
    ("fs1", ["foxone"]),
    ("fs2", ["foxone"]),
    ("btn", ["foxone"]),
    ("fox", ["foxone"]),
    ("peacock", ["peacock"]),
    ("telemundo", ["peacock"]),
    ("universo", ["peacock"]),
    ("usa net", ["peacock"]),
    ("cnbc", ["peacock"]),
    ("nbc", ["peacock"]),
    ("paramount+", ["paramount"]),
    ("cbssn", ["paramount"]),
    ("cbs", ["paramount"]),
    ("b/r sports", ["max"]),
    ("hbo max", ["max"]),
    ("trutv", ["max"]),
    ("tnt", ["max"]),
    ("tbs", ["max"]),
    ("max", ["max"]),
    ("prime video", ["prime"]),
    ("amazon", ["prime"]),
    ("tnf", ["prime"]),
    ("apple tv", ["appletv"]),
    ("netflix", ["netflix"]),
    ("youtube", ["youtube"]),
    ("disney+", ["disney"]),
    ("hulu", ["hulu"]),
]


def invalidate_watchroom_sports_caches() -> None:
    with _SPORTS_CACHE_LOCK:
        _SPORTS_CACHE.clear()


def _cache_get(key: str, ttl_sec: int, force: bool = False) -> Any:
    if force:
        return None
    with _SPORTS_CACHE_LOCK:
        hit = _SPORTS_CACHE.get(key)
        if not hit:
            return None
        ts, data = hit
        if time.monotonic() - ts <= ttl_sec:
            return data
        _SPORTS_CACHE.pop(key, None)
        return None


def _cache_set(key: str, data: Any) -> Any:
    now_mono = time.monotonic()
    with _SPORTS_CACHE_LOCK:
        if key not in _SPORTS_CACHE and len(_SPORTS_CACHE) >= _SPORTS_CACHE_MAX_ENTRIES:
            oldest_key = min(_SPORTS_CACHE.items(), key=lambda kv: kv[1][0])[0]
            _SPORTS_CACHE.pop(oldest_key, None)
        _SPORTS_CACHE[key] = (now_mono, data)
    return data


def _fetch_json(url: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    resp = requests.get(url, params=params or {}, headers=ESPN_HEADERS, timeout=8)
    resp.raise_for_status()
    payload = resp.json()
    return payload if isinstance(payload, dict) else {}


def list_sports_leagues() -> List[Dict[str, str]]:
    return [
        {
            "id": lg["id"],
            "name": lg["name"],
            "short_name": lg["short_name"],
            "sport": lg["sport"],
            "mode": lg["mode"],
        }
        for lg in SPORTS_LEAGUES
    ]


def _get_enabled_services(conn: sqlite3.Connection) -> List[str]:
    rows = conn.execute(
        "SELECT service_id FROM watchroom_subscriptions WHERE enabled = 1"
    ).fetchall()
    return [str(r["service_id"]) for r in rows]


def list_favorite_teams(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT id, league, team_id, team_name, team_abbr, logo_url, created_at
        FROM watchroom_sports_favorites
        ORDER BY id ASC
        """
    ).fetchall()
    out: List[Dict[str, Any]] = []
    for r in rows:
        lg = LEAGUE_BY_ID.get(r["league"])
        out.append(
            {
                "id": int(r["id"]),
                "league": r["league"],
                "league_name": lg["short_name"] if lg else r["league"].upper(),
                "team_id": str(r["team_id"]),
                "team_name": r["team_name"],
                "team_abbr": r["team_abbr"] or "",
                "logo_url": r["logo_url"],
                "created_at": r["created_at"],
            }
        )
    return out


def add_favorite_team(
    conn: sqlite3.Connection,
    league: str,
    team_id: str,
    team_name: str,
    team_abbr: str = "",
    logo_url: Optional[str] = None,
) -> Dict[str, Any]:
    clean_league = (league or "").strip().lower()
    if clean_league not in LEAGUE_BY_ID:
        raise ValueError(f"Unsupported league '{league}'.")
    clean_tid = str(team_id or "").strip()
    clean_name = (team_name or "").strip()
    if not clean_tid or not clean_name:
        raise ValueError("Team ID and team name are required.")
    clean_abbr = (team_abbr or "").strip().upper()[:12]
    clean_logo = (logo_url or "").strip() or None
    now = datetime.now(timezone.utc).isoformat()

    conn.execute(
        """
        INSERT INTO watchroom_sports_favorites
            (league, team_id, team_name, team_abbr, logo_url, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(league, team_id) DO UPDATE SET
            team_name = excluded.team_name,
            team_abbr = excluded.team_abbr,
            logo_url = COALESCE(excluded.logo_url, watchroom_sports_favorites.logo_url)
        """,
        (clean_league, clean_tid, clean_name, clean_abbr, clean_logo, now),
    )
    conn.commit()
    row = conn.execute(
        """
        SELECT id, league, team_id, team_name, team_abbr, logo_url, created_at
        FROM watchroom_sports_favorites
        WHERE league = ? AND team_id = ?
        """,
        (clean_league, clean_tid),
    ).fetchone()
    invalidate_watchroom_sports_caches()
    lg = LEAGUE_BY_ID[clean_league]
    return {
        "id": int(row["id"]),
        "league": row["league"],
        "league_name": lg["short_name"],
        "team_id": str(row["team_id"]),
        "team_name": row["team_name"],
        "team_abbr": row["team_abbr"] or "",
        "logo_url": row["logo_url"],
        "created_at": row["created_at"],
    }


def delete_favorite_team(conn: sqlite3.Connection, favorite_id: int) -> bool:
    cur = conn.execute(
        "DELETE FROM watchroom_sports_favorites WHERE id = ?",
        (int(favorite_id),),
    )
    conn.commit()
    deleted = cur.rowcount > 0
    if deleted:
        invalidate_watchroom_sports_caches()
    return deleted


def map_broadcasts_to_services(
    broadcasts: List[str],
    enabled_services: List[str],
) -> List[str]:
    matched: List[str] = []
    seen = set()
    for raw in broadcasts:
        low = (raw or "").strip().lower()
        if not low:
            continue
        for token, svc_ids in _BROADCAST_SERVICE_RULES:
            if token in low:
                for svc_id in svc_ids:
                    if svc_id not in seen:
                        seen.add(svc_id)
                        matched.append(svc_id)
                break

    if not enabled_services:
        return matched
    enabled_set = set(enabled_services)
    enabled_matches = [s for s in matched if s in enabled_set]
    return enabled_matches if enabled_matches else matched


def _extract_score(raw_score: Any) -> Optional[str]:
    if raw_score is None or raw_score == "":
        return None
    if isinstance(raw_score, dict):
        disp = raw_score.get("displayValue")
        if disp is not None and str(disp).strip() != "":
            return str(disp).strip()
        val = raw_score.get("value")
        if val is not None:
            if isinstance(val, float) and val.is_integer():
                return str(int(val))
            return str(val)
        return None
    return str(raw_score).strip() or None


def _extract_logo(team_obj: Dict[str, Any]) -> Optional[str]:
    direct = team_obj.get("logo")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    logos = team_obj.get("logos") or []
    if isinstance(logos, list):
        for entry in logos:
            if isinstance(entry, dict) and entry.get("href"):
                return str(entry["href"]).strip()
    return None


def _extract_broadcasts(comp: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    seen = set()

    def _add(val: Any) -> None:
        text = str(val or "").strip()
        if text and text not in seen:
            seen.add(text)
            out.append(text)

    for b in comp.get("broadcasts") or []:
        if not isinstance(b, dict):
            continue
        for name in b.get("names") or []:
            _add(name)
        media = b.get("media")
        if isinstance(media, dict):
            _add(media.get("shortName") or media.get("name"))

    for gb in comp.get("geoBroadcasts") or []:
        if not isinstance(gb, dict):
            continue
        media = gb.get("media")
        if isinstance(media, dict):
            _add(media.get("shortName") or media.get("name"))

    return out


def _extract_state_and_detail(ev: Dict[str, Any], comp: Dict[str, Any]) -> Tuple[str, str]:
    status = comp.get("status") or ev.get("status") or {}
    stype = status.get("type") or {}
    raw_state = str(stype.get("state") or "pre").lower()
    if raw_state == "in":
        state = "live"
    elif raw_state == "post":
        state = "final"
    else:
        state = "upcoming"
    detail = str(
        stype.get("shortDetail")
        or stype.get("detail")
        or stype.get("description")
        or ""
    ).strip()
    return state, detail


def _extract_event_links(
    ev: Dict[str, Any],
    primary_service: Optional[str],
) -> Tuple[Optional[str], Optional[str]]:
    gamecast_url: Optional[str] = None
    espn_watch: Optional[str] = None
    first_http: Optional[str] = None

    for link in ev.get("links") or []:
        if not isinstance(link, dict):
            continue
        href = str(link.get("href") or "").strip()
        if not href.startswith("http"):
            continue
        if first_http is None:
            first_http = href
        rels = [str(r).lower() for r in (link.get("rel") or [])]
        if "espn.com/watch" in href.lower() and espn_watch is None:
            espn_watch = href
        if any(r in ("gamecast", "summary", "live", "boxscore") for r in rels) and gamecast_url is None:
            gamecast_url = href

    if gamecast_url is None:
        gamecast_url = first_http

    watch_url = (
        espn_watch
        or (SERVICE_LIVE_WEB_URLS.get(primary_service) if primary_service else None)
        or gamecast_url
    )
    return watch_url, gamecast_url


def _parse_competitor(c: Dict[str, Any], fav_team_ids: set, state: str) -> Dict[str, Any]:
    team = c.get("team") or {}
    tid = str(team.get("id") or c.get("id") or "")
    name = str(
        team.get("displayName")
        or team.get("name")
        or c.get("displayName")
        or "TBD"
    )
    short_name = str(
        team.get("shortDisplayName")
        or team.get("nickname")
        or team.get("name")
        or name
    )
    abbr = str(team.get("abbreviation") or "").upper()
    records = c.get("records") or c.get("record") or []
    rec_summary: Optional[str] = None
    if isinstance(records, list) and records:
        first = records[0]
        if isinstance(first, dict):
            rec_summary = str(first.get("summary") or first.get("displayValue") or "").strip() or None

    curated = c.get("curatedRank") or {}
    raw_rank = curated.get("current") if isinstance(curated, dict) else None
    rank: Optional[int] = None
    if isinstance(raw_rank, (int, float)) and 1 <= int(raw_rank) <= 25:
        rank = int(raw_rank)

    score = _extract_score(c.get("score")) if state in ("live", "final") else None
    return {
        "team_id": tid,
        "name": name,
        "short_name": short_name,
        "abbr": abbr,
        "logo_url": _extract_logo(team),
        "score": score,
        "record": rec_summary,
        "rank": rank,
        "home_away": str(c.get("homeAway") or "").lower() or None,
        "winner": bool(c.get("winner", False)),
        "is_favorite": tid in fav_team_ids and tid != "",
    }


def _parse_espn_event(
    ev: Dict[str, Any],
    league_id: str,
    fav_team_ids: set,
    enabled_services: List[str],
) -> Optional[Dict[str, Any]]:
    lg = LEAGUE_BY_ID.get(league_id)
    if not lg:
        return None
    competitions = ev.get("competitions") or []
    comp = competitions[0] if competitions else {}
    state, status_detail = _extract_state_and_detail(ev, comp)
    broadcasts = _extract_broadcasts(comp)
    matched_services = map_broadcasts_to_services(broadcasts, enabled_services)
    primary_service = matched_services[0] if matched_services else None

    venue_obj = comp.get("venue") or {}
    venue_parts: List[str] = []
    if venue_obj.get("fullName"):
        venue_parts.append(str(venue_obj["fullName"]))
    addr = venue_obj.get("address") or {}
    if addr.get("city"):
        loc = str(addr["city"])
        if addr.get("state"):
            loc = f"{loc}, {addr['state']}"
        venue_parts.append(loc)
    venue = " · ".join(venue_parts) if venue_parts else None

    start_time = str(comp.get("date") or ev.get("date") or "")
    name = str(ev.get("name") or ev.get("shortName") or lg["name"])
    short_name = str(ev.get("shortName") or name)
    watch_url, gamecast_url = _extract_event_links(ev, primary_service)

    if lg["mode"] == "racing":
        leaders: List[str] = []
        if state in ("live", "final"):
            competitors = sorted(
                comp.get("competitors") or [],
                key=lambda item: int(item.get("order") or 999),
            )
            for idx, drv in enumerate(competitors[:3], start=1):
                athlete = drv.get("athlete") or {}
                dname = (
                    athlete.get("displayName")
                    or athlete.get("shortName")
                    or drv.get("displayName")
                )
                if dname:
                    leaders.append(f"{idx}. {dname}")

        is_fav = "indycar" in fav_team_ids
        return {
            "id": str(ev.get("id") or f"{league_id}-{start_time}"),
            "league": league_id,
            "league_name": lg["short_name"],
            "name": name,
            "short_name": short_name,
            "start_time": start_time,
            "state": state,
            "status_detail": status_detail,
            "venue": venue,
            "is_racing": True,
            "is_favorite": is_fav,
            "favorite_teams": [lg["team_name"]] if is_fav else [],
            "home": None,
            "away": None,
            "leaders": leaders,
            "broadcasts": broadcasts,
            "matched_services": matched_services,
            "primary_service": primary_service,
            "watch_url": watch_url,
            "gamecast_url": gamecast_url,
        }

    raw_comps = comp.get("competitors") or []
    home_comp: Optional[Dict[str, Any]] = None
    away_comp: Optional[Dict[str, Any]] = None
    for idx, rc in enumerate(raw_comps):
        parsed = _parse_competitor(rc, fav_team_ids, state)
        ha = parsed["home_away"]
        if ha == "home" and home_comp is None:
            home_comp = parsed
        elif ha == "away" and away_comp is None:
            away_comp = parsed
        elif away_comp is None and idx == 0:
            away_comp = parsed
        elif home_comp is None:
            home_comp = parsed

    if not home_comp and not away_comp:
        return None

    fav_names: List[str] = []
    for side in (away_comp, home_comp):
        if side and side["is_favorite"]:
            fav_names.append(side["short_name"] or side["name"])

    return {
        "id": str(ev.get("id") or f"{league_id}-{start_time}"),
        "league": league_id,
        "league_name": lg["short_name"],
        "name": name,
        "short_name": short_name,
        "start_time": start_time,
        "state": state,
        "status_detail": status_detail,
        "venue": venue,
        "is_racing": False,
        "is_favorite": bool(fav_names),
        "favorite_teams": fav_names,
        "home": home_comp,
        "away": away_comp,
        "leaders": [],
        "broadcasts": broadcasts,
        "matched_services": matched_services,
        "primary_service": primary_service,
        "watch_url": watch_url,
        "gamecast_url": gamecast_url,
    }


def get_league_teams(league: str, q: str = "", force: bool = False) -> List[Dict[str, Any]]:
    clean_league = (league or "").strip().lower()
    lg = LEAGUE_BY_ID.get(clean_league)
    if not lg:
        raise ValueError(f"Unsupported league '{league}'.")

    if lg["mode"] in ("national", "racing"):
        opt = {
            "league": clean_league,
            "team_id": lg["team_id"],
            "team_name": lg["team_name"],
            "team_abbr": lg["team_abbr"],
            "logo_url": lg.get("logo_url"),
        }
        ql = (q or "").strip().lower()
        if ql and ql not in opt["team_name"].lower() and ql not in opt["team_abbr"].lower():
            return []
        return [opt]

    cache_key = f"teams:{clean_league}"
    teams = _cache_get(cache_key, TEAMS_TTL_SEC, force=force)
    if teams is None:
        url = f"{ESPN_SITE_BASE}/{lg['espn_path']}/teams"
        payload = _fetch_json(url, params={"limit": "500"})
        parsed: List[Dict[str, Any]] = []
        for sport_entry in payload.get("sports") or []:
            for league_entry in sport_entry.get("leagues") or []:
                for tw in league_entry.get("teams") or []:
                    t = tw.get("team") if isinstance(tw, dict) and "team" in tw else tw
                    if not isinstance(t, dict) or not t.get("id"):
                        continue
                    parsed.append(
                        {
                            "league": clean_league,
                            "team_id": str(t["id"]),
                            "team_name": str(t.get("displayName") or t.get("name") or ""),
                            "team_abbr": str(t.get("abbreviation") or "").upper(),
                            "logo_url": _extract_logo(t),
                        }
                    )
        parsed.sort(key=lambda item: item["team_name"].lower())
        teams = _cache_set(cache_key, parsed)

    ql = (q or "").strip().lower()
    if not ql:
        return list(teams)
    return [
        t
        for t in teams
        if ql in t["team_name"].lower() or ql in t["team_abbr"].lower()
    ]


def _fetch_scoreboard_payload(
    league_id: str,
    dates_param: Optional[str] = None,
    force: bool = False,
) -> Dict[str, Any]:
    lg = LEAGUE_BY_ID[league_id]
    params = dict(lg.get("scoreboard_params") or {})
    if dates_param:
        params["dates"] = dates_param
    cache_key = f"sb:{league_id}:{dates_param or 'today'}"
    cached = _cache_get(cache_key, SCOREBOARD_TTL_SEC, force=force)
    if cached is not None:
        return cached
    url = f"{ESPN_SITE_BASE}/{lg['espn_path']}/scoreboard"
    data = _fetch_json(url, params=params)
    return _cache_set(cache_key, data)


def _fetch_team_schedule_payload(
    league_id: str,
    team_id: str,
    fixture: bool = False,
    force: bool = False,
) -> Dict[str, Any]:
    lg = LEAGUE_BY_ID[league_id]
    base = ESPN_WEB_BASE if lg["mode"] == "national" else ESPN_SITE_BASE
    params: Dict[str, Any] = {"fixture": "true"} if fixture else {}
    cache_key = f"sched:{league_id}:{team_id}:{int(fixture)}"
    cached = _cache_get(cache_key, SCHEDULE_TTL_SEC, force=force)
    if cached is not None:
        return cached
    url = f"{base}/{lg['espn_path']}/teams/{team_id}/schedule"
    data = _fetch_json(url, params=params)
    return _cache_set(cache_key, data)


def _parse_iso_dt(value: str) -> Optional[datetime]:
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        normalized = raw.replace("Z", "+00:00")
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _event_touches_team(ev: Dict[str, Any], league_id: str, team_id: str) -> bool:
    if ev["league"] != league_id:
        return False
    if league_id == "indycar":
        return team_id == "indycar"
    for side_key in ("home", "away"):
        side = ev.get(side_key)
        if side and str(side.get("team_id")) == str(team_id):
            return True
    return False


def get_my_teams_slate(
    conn: sqlite3.Connection,
    days_ahead: int = 14,
    force: bool = False,
) -> Dict[str, Any]:
    favorites = list_favorite_teams(conn)
    enabled_services = _get_enabled_services(conn)
    fav_ids_by_league: Dict[str, set] = {}
    for f in favorites:
        fav_ids_by_league.setdefault(f["league"], set()).add(str(f["team_id"]))

    now_utc = datetime.now(timezone.utc)
    curr_year = now_utc.year
    tasks: List[Tuple[str, str, Any]] = []

    with ThreadPoolExecutor(max_workers=8) as pool:
        future_map: Dict[Any, Tuple[str, str, Optional[str]]] = {}

        # Today's scoreboards for active team leagues (provides freshest live clock & broadcasts)
        seen_sb_leagues = set()
        for f in favorites:
            lid = f["league"]
            if lid in seen_sb_leagues:
                continue
            seen_sb_leagues.add(lid)
            lg = LEAGUE_BY_ID.get(lid)
            if not lg:
                continue
            if lg["mode"] == "team":
                fut = pool.submit(_fetch_scoreboard_payload, lid, None, force)
                future_map[fut] = ("scoreboard", lid, None)
            elif lg["mode"] == "racing":
                fut = pool.submit(_fetch_scoreboard_payload, lid, str(curr_year), force)
                future_map[fut] = ("scoreboard", lid, None)
                if now_utc.month >= 10:
                    fut_next = pool.submit(_fetch_scoreboard_payload, lid, str(curr_year + 1), force)
                    future_map[fut_next] = ("scoreboard", lid, None)

        # Team / national schedules
        for f in favorites:
            lid = f["league"]
            tid = str(f["team_id"])
            lg = LEAGUE_BY_ID.get(lid)
            if not lg:
                continue
            if lg["mode"] == "team":
                fut = pool.submit(_fetch_team_schedule_payload, lid, tid, False, force)
                future_map[fut] = ("schedule", lid, tid)
            elif lg["mode"] == "national":
                fut_fix = pool.submit(_fetch_team_schedule_payload, lid, tid, True, force)
                future_map[fut_fix] = ("schedule", lid, tid)
                fut_res = pool.submit(_fetch_team_schedule_payload, lid, tid, False, force)
                future_map[fut_res] = ("schedule", lid, tid)

        errors: List[str] = []
        schedule_events: Dict[Tuple[str, str], Dict[str, Any]] = {}
        scoreboard_events: Dict[Tuple[str, str], Dict[str, Any]] = {}
        team_records: Dict[Tuple[str, str], str] = {}

        for fut in as_completed(future_map):
            kind, lid, tid = future_map[fut]
            fav_set = fav_ids_by_league.get(lid, set())
            try:
                payload = fut.result()
            except Exception as exc:
                label = LEAGUE_BY_ID.get(lid, {}).get("short_name", lid)
                errors.append(f"{label} ({tid or 'scoreboard'}): {exc}")
                continue

            if kind == "schedule" and tid:
                team_meta = payload.get("team") or {}
                rec = str(team_meta.get("recordSummary") or "").strip()
                if rec:
                    team_records[(lid, tid)] = rec

            for raw_ev in payload.get("events") or []:
                parsed = _parse_espn_event(raw_ev, lid, fav_set, enabled_services)
                if not parsed:
                    continue
                if not parsed["is_favorite"]:
                    continue
                key = (lid, parsed["id"])
                if kind == "scoreboard":
                    scoreboard_events[key] = parsed
                else:
                    schedule_events[key] = parsed

    # Merge preferring fresh scoreboard entries over schedule stubs
    merged_map: Dict[Tuple[str, str], Dict[str, Any]] = dict(schedule_events)
    merged_map.update(scoreboard_events)
    all_fav_events = list(merged_map.values())

    cutoff = now_utc + timedelta(days=days_ahead)
    live_games: List[Dict[str, Any]] = []
    within_window: Dict[Tuple[str, str], Dict[str, Any]] = {}
    all_upcoming: List[Dict[str, Any]] = []
    finals: List[Dict[str, Any]] = []

    for ev in all_fav_events:
        if ev["state"] == "live":
            live_games.append(ev)
        elif ev["state"] == "upcoming":
            all_upcoming.append(ev)
            dt = _parse_iso_dt(ev["start_time"])
            if dt is None or dt <= cutoff:
                within_window[(ev["league"], ev["id"])] = ev
        elif ev["state"] == "final":
            finals.append(ev)

    live_games.sort(key=lambda e: e["start_time"] or "")
    all_upcoming.sort(key=lambda e: e["start_time"] or "9999")
    finals.sort(key=lambda e: e["start_time"] or "", reverse=True)

    # Guarantee at least the next upcoming event per tracked favorite team even if > days_ahead
    for f in favorites:
        lid = f["league"]
        tid = str(f["team_id"])
        for ev in all_upcoming:
            if _event_touches_team(ev, lid, tid):
                within_window[(ev["league"], ev["id"])] = ev
                break

    upcoming_games = sorted(within_window.values(), key=lambda e: e["start_time"] or "9999")
    recent_results = finals[:12]

    # Build per-team summary cards
    team_cards: List[Dict[str, Any]] = []
    for f in favorites:
        lid = f["league"]
        tid = str(f["team_id"])
        next_game = next(
            (e for e in live_games if _event_touches_team(e, lid, tid)),
            None,
        )
        if next_game is None:
            next_game = next(
                (e for e in all_upcoming if _event_touches_team(e, lid, tid)),
                None,
            )
        last_game = next(
            (e for e in finals if _event_touches_team(e, lid, tid)),
            None,
        )
        rec = team_records.get((lid, tid))
        if not rec:
            for ref_ev in (next_game, last_game):
                if not ref_ev:
                    continue
                for side_key in ("home", "away"):
                    side = ref_ev.get(side_key)
                    if side and str(side.get("team_id")) == tid and side.get("record"):
                        rec = side["record"]
                        break
                if rec:
                    break

        team_cards.append(
            {
                "favorite_id": f["id"],
                "league": lid,
                "league_name": f["league_name"],
                "team_id": tid,
                "team_name": f["team_name"],
                "team_abbr": f["team_abbr"],
                "logo_url": f["logo_url"],
                "record": rec,
                "next_game": next_game,
                "last_game": last_game,
            }
        )

    return {
        "live_games": live_games,
        "upcoming_games": upcoming_games,
        "recent_results": recent_results,
        "team_cards": team_cards,
        "favorites": favorites,
        "errors": errors,
        "updated_at": now_utc.isoformat(),
    }


def _normalize_date_param(date_str: str) -> Tuple[str, str]:
    clean = (date_str or "").strip()
    if not clean:
        today = datetime.now().date()
        return today.strftime("%Y-%m-%d"), today.strftime("%Y%m%d")
    digits = clean.replace("-", "")
    if len(digits) == 8 and digits.isdigit():
        iso = f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
        return iso, digits
    raise ValueError("Date must be formatted as YYYY-MM-DD.")


def _event_local_date(start_time: str) -> Optional[str]:
    dt = _parse_iso_dt(start_time)
    if dt is None:
        return None
    return dt.astimezone().date().isoformat()


def get_league_scoreboard(
    conn: sqlite3.Connection,
    league: str = "all",
    date_str: str = "",
    top25_only: bool = False,
    force: bool = False,
) -> Dict[str, Any]:
    clean_league = (league or "all").strip().lower()
    if clean_league != "all" and clean_league not in LEAGUE_BY_ID:
        raise ValueError(f"Unsupported league '{league}'.")

    iso_date, espn_date = _normalize_date_param(date_str)
    today_iso = datetime.now().date().isoformat()
    enabled_services = _get_enabled_services(conn)
    favorites = list_favorite_teams(conn)
    fav_ids_by_league: Dict[str, set] = {}
    for f in favorites:
        fav_ids_by_league.setdefault(f["league"], set()).add(str(f["team_id"]))

    target_leagues = (
        [lg["id"] for lg in SPORTS_LEAGUES]
        if clean_league == "all"
        else [clean_league]
    )
    year_str = espn_date[:4]

    events_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
    errors: List[str] = []

    with ThreadPoolExecutor(max_workers=8) as pool:
        future_map: Dict[Any, str] = {}
        for lid in target_leagues:
            lg = LEAGUE_BY_ID[lid]
            if lg["mode"] == "team":
                fut = pool.submit(_fetch_scoreboard_payload, lid, espn_date, force)
                future_map[fut] = lid
            elif lg["mode"] == "national":
                if clean_league == "all":
                    if iso_date <= today_iso:
                        fut_res = pool.submit(_fetch_team_schedule_payload, lid, lg["team_id"], False, force)
                        future_map[fut_res] = lid
                    if iso_date >= today_iso:
                        fut_fix = pool.submit(_fetch_team_schedule_payload, lid, lg["team_id"], True, force)
                        future_map[fut_fix] = lid
                else:
                    fut_fix = pool.submit(_fetch_team_schedule_payload, lid, lg["team_id"], True, force)
                    future_map[fut_fix] = lid
                    fut_res = pool.submit(_fetch_team_schedule_payload, lid, lg["team_id"], False, force)
                    future_map[fut_res] = lid
            elif lg["mode"] == "racing":
                fut = pool.submit(_fetch_scoreboard_payload, lid, year_str, force)
                future_map[fut] = lid

        for fut in as_completed(future_map):
            lid = future_map[fut]
            fav_set = fav_ids_by_league.get(lid, set())
            mode = LEAGUE_BY_ID[lid]["mode"]
            try:
                payload = fut.result()
            except Exception as exc:
                errors.append(f"{LEAGUE_BY_ID[lid]['short_name']}: {exc}")
                continue

            for raw_ev in payload.get("events") or []:
                parsed = _parse_espn_event(raw_ev, lid, fav_set, enabled_services)
                if not parsed:
                    continue
                if clean_league == "all" and mode in ("national", "racing"):
                    if _event_local_date(parsed["start_time"]) != iso_date:
                        continue
                if (
                    top25_only
                    and lid in ("ncaafb", "ncaabb")
                    and not (
                        parsed["is_favorite"]
                        or (parsed.get("home") or {}).get("rank")
                        or (parsed.get("away") or {}).get("rank")
                    )
                ):
                    continue
                events_map[(lid, parsed["id"])] = parsed

    events = list(events_map.values())
    state_rank = {"live": 0, "upcoming": 1, "final": 2}
    events.sort(
        key=lambda e: (
            0 if e["is_favorite"] else 1,
            state_rank.get(e["state"], 3),
            e["start_time"] or "",
        )
    )

    return {
        "league": clean_league,
        "date": iso_date,
        "events": events,
        "errors": errors,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def _extract_video_stream_url(vid: Dict[str, Any]) -> Optional[str]:
    links = vid.get("links") or {}
    source = links.get("source") or {}
    candidates = [
        (source.get("HD") or {}).get("href") if isinstance(source.get("HD"), dict) else None,
        (source.get("mezzanine") or {}).get("href") if isinstance(source.get("mezzanine"), dict) else None,
        (source.get("full") or {}).get("href") if isinstance(source.get("full"), dict) else None,
        source.get("href"),
        ((links.get("mobile") or {}).get("source") or {}).get("href")
        if isinstance(links.get("mobile"), dict)
        else None,
    ]
    for cand in candidates:
        url = str(cand or "").strip()
        if url.startswith("http"):
            return url
    return None


def get_game_center(
    conn: sqlite3.Connection,
    league: str,
    event_id: str,
    force: bool = False,
) -> Dict[str, Any]:
    clean_league = (league or "").strip().lower()
    lg = LEAGUE_BY_ID.get(clean_league)
    if not lg:
        raise ValueError(f"Unsupported league '{league}'.")
    clean_eid = str(event_id or "").strip()
    if not clean_eid:
        raise ValueError("Event ID is required.")

    enabled_services = _get_enabled_services(conn)
    favorites = list_favorite_teams(conn)
    fav_set = {str(f["team_id"]) for f in favorites if f["league"] == clean_league}

    cache_key = f"gc:{clean_league}:{clean_eid}"
    payload = _cache_get(cache_key, GAMECENTER_TTL_SEC, force=force)
    if payload is None:
        url = f"{ESPN_SITE_BASE}/{lg['espn_path']}/summary"
        payload = _fetch_json(url, params={"event": clean_eid})
        _cache_set(cache_key, payload)

    header = payload.get("header") or {}
    comp = (header.get("competitions") or [{}])[0]
    state, status_detail = _extract_state_and_detail(header, comp)
    broadcasts = _extract_broadcasts(comp)
    matched_services = map_broadcasts_to_services(broadcasts, enabled_services)
    primary_service = matched_services[0] if matched_services else None
    watch_url, gamecast_url = _extract_event_links(header, primary_service)
    if not watch_url and primary_service:
        watch_url = SERVICE_LIVE_WEB_URLS.get(primary_service)

    venue_obj = (payload.get("gameInfo") or {}).get("venue") or comp.get("venue") or {}
    venue_parts: List[str] = []
    if venue_obj.get("fullName"):
        venue_parts.append(str(venue_obj["fullName"]))
    addr = venue_obj.get("address") or {}
    if addr.get("city"):
        loc = str(addr["city"])
        if addr.get("state"):
            loc = f"{loc}, {addr['state']}"
        venue_parts.append(loc)
    venue = " · ".join(venue_parts) if venue_parts else None

    home_comp: Optional[Dict[str, Any]] = None
    away_comp: Optional[Dict[str, Any]] = None
    for idx, rc in enumerate(comp.get("competitors") or []):
        parsed = _parse_competitor(rc, fav_set, state)
        ha = parsed["home_away"]
        if ha == "home" and home_comp is None:
            home_comp = parsed
        elif ha == "away" and away_comp is None:
            away_comp = parsed
        elif away_comp is None and idx == 0:
            away_comp = parsed
        elif home_comp is None:
            home_comp = parsed

    if away_comp and home_comp:
        name = f"{away_comp['name']} at {home_comp['name']}"
        short_name = f"{away_comp['abbr'] or away_comp['short_name']} @ {home_comp['abbr'] or home_comp['short_name']}"
    else:
        name = str(header.get("name") or lg["name"])
        short_name = str(header.get("shortName") or name)

    # Playable MP4 highlights
    highlights: List[Dict[str, Any]] = []
    seen_vids = set()
    for vid in payload.get("videos") or []:
        if not isinstance(vid, dict):
            continue
        video_url = _extract_video_stream_url(vid)
        if not video_url:
            continue
        vid_id = str(vid.get("id") or video_url)
        if vid_id in seen_vids:
            continue
        seen_vids.add(vid_id)
        web_href = ((vid.get("links") or {}).get("web") or {}).get("href")
        dur_raw = vid.get("duration")
        duration_sec = int(dur_raw) if isinstance(dur_raw, (int, float)) else None
        highlights.append(
            {
                "id": vid_id,
                "title": str(vid.get("headline") or vid.get("title") or "Game Highlight"),
                "description": str(vid.get("description") or "").strip(),
                "duration_sec": duration_sec,
                "thumbnail_url": str(vid.get("thumbnail") or "").strip() or None,
                "video_url": video_url,
                "web_url": str(web_href).strip() if web_href else None,
            }
        )
        if len(highlights) >= 10:
            break

    # Scoring / key plays
    raw_plays = payload.get("scoringPlays") or payload.get("keyEvents") or []
    if not raw_plays and payload.get("plays"):
        raw_plays = [p for p in payload.get("plays") if isinstance(p, dict) and p.get("scoringPlay")]

    scoring_plays: List[Dict[str, Any]] = []
    for idx, play in enumerate(raw_plays):
        if not isinstance(play, dict):
            continue
        text = str(play.get("text") or play.get("shortText") or "").strip()
        if not text:
            continue
        period_obj = play.get("period") or {}
        period_str = str(
            period_obj.get("displayValue")
            or (f"P{period_obj['number']}" if period_obj.get("number") else "")
        ).strip()
        clock_obj = play.get("clock") or {}
        clock_str = str(clock_obj.get("displayValue") or "").strip()
        team_obj = play.get("team") or {}
        score_text: Optional[str] = None
        if play.get("awayScore") is not None and play.get("homeScore") is not None:
            score_text = f"{play['awayScore']}-{play['homeScore']}"
        scoring_plays.append(
            {
                "id": str(play.get("id") or f"play-{idx}"),
                "period": period_str,
                "clock": clock_str,
                "team_abbr": str(team_obj.get("abbreviation") or "").upper() or None,
                "team_logo": _extract_logo(team_obj),
                "text": text,
                "score_text": score_text,
            }
        )
    scoring_plays = scoring_plays[-30:]

    # Team stats comparison
    team_stats: List[Dict[str, str]] = []
    box_teams = (payload.get("boxscore") or {}).get("teams") or []
    if len(box_teams) >= 2:
        away_box = next(
            (b for b in box_teams if str((b.get("team") or {}).get("id")) == str((away_comp or {}).get("team_id"))),
            box_teams[0],
        )
        home_box = next(
            (b for b in box_teams if str((b.get("team") or {}).get("id")) == str((home_comp or {}).get("team_id"))),
            box_teams[1],
        )
        home_stat_map: Dict[str, str] = {}
        for st in home_box.get("statistics") or []:
            key = str(st.get("label") or st.get("name") or "").strip()
            if key:
                home_stat_map[key] = str(st.get("displayValue") or st.get("value") or "")
        for st in away_box.get("statistics") or []:
            label = str(st.get("label") or st.get("name") or "").strip()
            if not label or label not in home_stat_map:
                continue
            team_stats.append(
                {
                    "label": label,
                    "away_value": str(st.get("displayValue") or st.get("value") or "-"),
                    "home_value": home_stat_map[label] or "-",
                }
            )
            if len(team_stats) >= 14:
                break

    # Game leaders
    leaders: List[Dict[str, Any]] = []
    for team_block in payload.get("leaders") or []:
        if not isinstance(team_block, dict):
            continue
        t_abbr = str((team_block.get("team") or {}).get("abbreviation") or "").upper() or None
        for cat in team_block.get("leaders") or []:
            top = (cat.get("leaders") or [None])[0]
            if not isinstance(top, dict):
                continue
            athlete = top.get("athlete") or {}
            headshot = athlete.get("headshot") or {}
            leaders.append(
                {
                    "category": str(cat.get("displayName") or cat.get("name") or "Leader"),
                    "team_abbr": t_abbr,
                    "athlete_name": str(athlete.get("displayName") or athlete.get("shortName") or ""),
                    "display_value": str(top.get("displayValue") or ""),
                    "headshot_url": str(headshot.get("href") or "").strip() or None,
                }
            )
            if len(leaders) >= 9:
                break
        if len(leaders) >= 9:
            break

    # Win probability
    win_prob_home: Optional[float] = None
    win_prob_away: Optional[float] = None
    wp_list = payload.get("winprobability") or []
    if isinstance(wp_list, list) and wp_list:
        last_wp = wp_list[-1]
        if isinstance(last_wp, dict) and last_wp.get("homeWinPercentage") is not None:
            raw_p = float(last_wp["homeWinPercentage"])
            pct_h = raw_p * 100.0 if raw_p <= 1.0 else raw_p
            win_prob_home = round(max(0.0, min(100.0, pct_h)), 1)
            win_prob_away = round(max(0.0, min(100.0, 100.0 - win_prob_home)), 1)
    if win_prob_home is None:
        pred = ((payload.get("predictor") or {}).get("homeTeam") or {}).get("gameProjection")
        if pred is not None:
            try:
                win_prob_home = round(max(0.0, min(100.0, float(pred))), 1)
                win_prob_away = round(max(0.0, min(100.0, 100.0 - win_prob_home)), 1)
            except (TypeError, ValueError):
                pass

    return {
        "event_id": clean_eid,
        "league": clean_league,
        "league_name": lg["short_name"],
        "name": name,
        "short_name": short_name,
        "start_time": str(comp.get("date") or ""),
        "state": state,
        "status_detail": status_detail,
        "venue": venue,
        "home": home_comp,
        "away": away_comp,
        "broadcasts": broadcasts,
        "matched_services": matched_services,
        "primary_service": primary_service,
        "watch_url": watch_url,
        "gamecast_url": gamecast_url,
        "win_prob_home": win_prob_home,
        "win_prob_away": win_prob_away,
        "highlights": highlights,
        "scoring_plays": scoring_plays,
        "team_stats": team_stats,
        "leaders": leaders,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
