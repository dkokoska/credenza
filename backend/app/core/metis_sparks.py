"""Adaptive Sparks Engine for Metis nudges.

Delivers unpredictable, high-signal brain-candy nudges strictly in-app (zero Telegram spam):
1. spark_debate     — Wildcard Debate Curveball (Alpha holding / Metis Portfolio / non-market)
2. spark_hidden_gem — Obscure S&P 500 Hidden Gem you don't own or stage
3. spark_history    — On-This-Day History curiosity anchored to today's calendar date
4. spark_riddle     — Quick Tactical Riddle / Trivia teaser
5. spark_curiosity  — Cross-domain mental model / mind-bending fact

Learns from explicit 👍/👎 feedback via adaptive per-flavor weights (0.2x–3.0x),
fires at 2–3 jittered awake-hour ET slots per day (never back-to-back same flavor,
30-day title dedup), and uses local Ollama first with clean deterministic fallback.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import logging
import os
import random
import sqlite3
import time
from typing import Any, Dict, List, Optional
from urllib.parse import quote
from zoneinfo import ZoneInfo

from .llm import background_local_llm_scope, is_interactive_local_llm_busy
from .llm_local import call_local_loaded_json
from .metis_db import add_nudge_if_new, get_metis_config
from .runtime_scope import is_briefcase_standalone

logger = logging.getLogger(__name__)

SPARK_FLAVORS: tuple[str, ...] = (
    "spark_debate",
    "spark_hidden_gem",
    "spark_history",
    "spark_riddle",
    "spark_curiosity",
)

SPARK_FLAVOR_LABELS: Dict[str, str] = {
    "spark_debate": "Debate Spark",
    "spark_hidden_gem": "Hidden Gem",
    "spark_history": "On This Day",
    "spark_riddle": "Brain Teaser",
    "spark_curiosity": "Wildcard",
}

_DEBATE_FALLBACKS: tuple[tuple[str, str], ...] = (
    ("AI CapEx: Bubble or Railroad?", "What if hyperscaler AI spending mirrors 1890s railroads—transformative for society, brutal for peak-cycle equity buyers?"),
    ("Should Cash Beat Bonds Forever?", "With fiscal deficits structurally wide, argue against holding long-duration Treasuries in a concentrated equity portfolio."),
    ("Are Buybacks Better Than Dividends?", "Is a company buying back stock at 28x forward earnings actually destroying shareholder value compared to a boring dividend?"),
    ("The 20% Rule on Conviction", "When a thesis is working, is trimming winners for position-size rules protecting you—or systematically cutting your compounders?"),
    ("Is Remote Work Permanently Priced In?", "Steelman the case that in-person density regains a major productivity premium over the next 5 years."),
    ("Will Open-Weight Models Win?", "Defend the thesis that open-weight local models compress frontier API margins faster than cloud providers can monetize agents."),
)

_RIDDLE_BANK: tuple[tuple[str, str], ...] = (
    ("Quick Brain Teaser: The Silent Auction", "Two bidders agree to pay whatever the higher bid is—even if they lose. If a $20 bill is auctioned starting at $1, where does rational bidding break?"),
    ("Probability Check: The Coin Streak", "You flip a fair coin until you see H-T vs. H-H. Both are equally likely in 2 flips—so which takes fewer flips on average to appear first?"),
    ("Game Theory: The 2/3 Average", "Everyone in a room picks a number from 0 to 100. Closest to 2/3 of the average wins. What's the Nash equilibrium—and what wins in real life?"),
    ("Market Riddle: The 10% Round Trip", "A stock drops 20% on earnings and rallies 20% the next week. Why are you still down 4%—and what gain recovers a 50% drawdown?"),
    ("Logic Puzzle: Three Mislabelled Jars", "Three jars labelled Apples, Oranges, and Mixed are ALL wrong. How many pieces of fruit do you need to pull to label all three with certainty?"),
    ("Base Rate Trap: The Rare Signal", "A crash indicator fires with 95% accuracy on a 1-in-100 event. When it flashes red today, is a crash actually more likely than not?"),
)

_CURIOSITY_BANK: tuple[tuple[str, str], ...] = (
    ("Goodhart's Law in Daily Life", "When a measure becomes a target, it ceases to be a good measure—from quarterly EPS beats to screen-time streaks. Where is it biting you subtly right now?"),
    ("The Lindy Effect", "For non-perishable ideas, books, and technologies, future life expectancy often scales with current age. What tool in your stack will outlast today's hype?"),
    ("Chesterton's Fence", "Never tear down a guardrail until you know why it was built. Which 'annoying' rule in your routine or playbook is quietly preventing a blowup?"),
    ("Survivorship Bias in Great Stories", "Every overnight win hides ten identical bets that hit zero. What looks like genius in your winners that might actually be variance?"),
    ("The Map Is Not the Territory", "Models compress reality so we can act—until the regime shifts and the omitted variable becomes the only variable. What's missing from your dashboard?"),
    ("Second-Order Thinking", "First-order: 'This news is bullish.' Second-order: 'Everyone already priced that in—who has to sell if guidance merely meets?'"),
    ("Antifragile Buffers", "Redundancy looks wasteful right up until the day it buys you the best entry of the year while everyone else is forced to de-risk."),
    ("Scale Free Surprises", "In power-law worlds, the single biggest observation dwarfs the sum of the next nine. Are you spending time on the 1% lever or the 99% noise?"),
)

_HISTORY_FALLBACKS: Dict[tuple[int, int], tuple[str, str]] = {
    (12, 31): ("On This Day (1904): First Times Square Drop", "New York rang in the new year at Longacre Square—just renamed Times Square—setting off a century of live countdown spectacle."),
    (1, 1): ("On This Day (1999): Euro Launches Electronically", "Eleven European nations officially launched the euro electronically across wholesale financial markets, reshaping global FX overnight."),
    (1, 2): ("On This Day (1959): Luna 1 Escapes Earth", "Luna 1 missed the Moon by 3,700 miles and accidentally became the first human-made object to orbit the Sun."),
}

_GENERAL_HISTORY_BANK: tuple[tuple[str, str], ...] = (
    ("Market History: The 1720 South Sea Folly", "Isaac Newton sold his South Sea shares for a tidy profit, watched friends get rich, bought back near the top, and reportedly sighed he could calculate motions of stars—not the madness of people."),
    ("History Note: The Buttonwood Agreement (1792)", "Twenty-four brokers signed a two-sentence pact under a Wall Street sycamore tree, laying the blueprint for what became the NYSE."),
    ("History Note: The First Index Fund (1976)", "Wall Street mocked Jack Bogle's first retail index fund as 'Bogle's Folly'—raising just $11M against a $150M target before quietly reshaping finance."),
    ("Tech History: Moore's Observation (1965)", "Gordon Moore's famous doubling prediction began as a pragmatic engineering sketch in Electronics Magazine—and became a self-fulfilling industry pacemaker."),
    ("Science History: The Accidental Microwave", "Percy Spencer noticed a candy bar melting in his pocket beside an active radar magnetron in 1945—turning wartime physics into a kitchen staple."),
)


def _et_now(now_utc: Optional[datetime] = None) -> datetime:
    base = now_utc or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    try:
        return base.astimezone(ZoneInfo("America/New_York"))
    except Exception:
        return base.astimezone(timezone(timedelta(hours=-5)))


def ensure_spark_tables(conn: sqlite3.Connection) -> None:
    from .database import table_exists

    if table_exists(conn, "metis_nudge_feedback") and table_exists(conn, "metis_spark_prefs"):
        return
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS metis_nudge_feedback (
            nudge_id INTEGER PRIMARY KEY,
            category TEXT NOT NULL,
            rating INTEGER NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS metis_spark_prefs (
            flavor TEXT PRIMARY KEY,
            weight REAL NOT NULL DEFAULT 1.0,
            upvotes INTEGER NOT NULL DEFAULT 0,
            downvotes INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        );
        """
    )


def get_spark_prefs(conn: sqlite3.Connection) -> Dict[str, Dict[str, Any]]:
    ensure_spark_tables(conn)
    out: Dict[str, Dict[str, Any]] = {
        fl: {
            "flavor": fl,
            "label": SPARK_FLAVOR_LABELS[fl],
            "weight": 1.0,
            "upvotes": 0,
            "downvotes": 0,
        }
        for fl in SPARK_FLAVORS
    }
    rows = conn.execute("SELECT flavor, weight, upvotes, downvotes FROM metis_spark_prefs").fetchall()
    for r in rows:
        fl = str(r["flavor"])
        if fl in out:
            out[fl]["weight"] = round(float(r["weight"]), 3)
            out[fl]["upvotes"] = int(r["upvotes"])
            out[fl]["downvotes"] = int(r["downvotes"])
    return out


def record_nudge_feedback(conn: sqlite3.Connection, nudge_id: int, rating: int) -> Dict[str, Any]:
    ensure_spark_tables(conn)
    if rating not in (-1, 1):
        raise ValueError("rating must be 1 or -1")
    nrow = conn.execute("SELECT id, category FROM metis_nudges WHERE id = ?", (int(nudge_id),)).fetchone()
    if nrow is None:
        raise KeyError(f"Nudge {nudge_id} not found")
    category = str(nrow["category"])
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO metis_nudge_feedback (nudge_id, category, rating, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(nudge_id) DO UPDATE SET
            rating = excluded.rating,
            category = excluded.category,
            updated_at = excluded.updated_at
        """,
        (int(nudge_id), category, int(rating), now_iso),
    )

    if category in SPARK_FLAVORS:
        cnt = conn.execute(
            """
            SELECT
                SUM(CASE WHEN rating = 1 THEN 1 ELSE 0 END) AS ups,
                SUM(CASE WHEN rating = -1 THEN 1 ELSE 0 END) AS downs
            FROM metis_nudge_feedback
            WHERE category = ?
            """,
            (category,),
        ).fetchone()
        ups = int(cnt["ups"] or 0)
        downs = int(cnt["downs"] or 0)
        weight = max(0.2, min(3.0, round(1.0 + 0.35 * ups - 0.25 * downs, 3)))
        conn.execute(
            """
            INSERT INTO metis_spark_prefs (flavor, weight, upvotes, downvotes, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(flavor) DO UPDATE SET
                weight = excluded.weight,
                upvotes = excluded.upvotes,
                downvotes = excluded.downvotes,
                updated_at = excluded.updated_at
            """,
            (category, weight, ups, downs, now_iso),
        )
    conn.commit()
    return {
        "nudge_id": int(nudge_id),
        "category": category,
        "rating": int(rating),
        "prefs": get_spark_prefs(conn),
    }


def daily_spark_slot_minutes(today_et: str, count: int = 3) -> List[int]:
    """Return deterministic-per-day jittered awake-hour ET minute-of-day slots."""
    rng = random.Random(f"credenza-spark:{today_et}")
    windows = [
        (9 * 60 + 30, 12 * 60 + 15),   # Morning window
        (13 * 60 + 15, 16 * 60 + 30),  # Afternoon window
        (17 * 60 + 30, 20 * 60 + 30),  # Evening window
    ]
    slots = [rng.randint(lo, hi) for lo, hi in windows[: max(1, min(3, count))]]
    return sorted(slots)


def _recent_spark_history(conn: sqlite3.Connection, days: int = 30) -> tuple[set[str], Optional[str]]:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    placeholders = ",".join("?" for _ in SPARK_FLAVORS)
    rows = conn.execute(
        f"""
        SELECT category, title FROM metis_nudges
        WHERE category IN ({placeholders}) AND created_at >= ?
        ORDER BY id DESC
        """,
        (*SPARK_FLAVORS, cutoff),
    ).fetchall()
    titles = {str(r["title"]).strip().lower() for r in rows}
    last_flavor = str(rows[0]["category"]) if rows else None
    return titles, last_flavor


def pick_next_spark_flavor(
    conn: sqlite3.Connection,
    *,
    preferred_flavor: Optional[str] = None,
    rng: Optional[random.Random] = None,
) -> str:
    if preferred_flavor and preferred_flavor in SPARK_FLAVORS:
        return preferred_flavor
    prefs = get_spark_prefs(conn)
    _, last_flavor = _recent_spark_history(conn, days=7)
    pool = [fl for fl in SPARK_FLAVORS if fl != last_flavor] or list(SPARK_FLAVORS)
    if is_briefcase_standalone():
        pool = [fl for fl in pool if fl != "spark_hidden_gem"] or pool
    weights = [max(0.2, float(prefs.get(fl, {}).get("weight", 1.0))) for fl in pool]
    chooser = rng or random
    return chooser.choices(pool, weights=weights, k=1)[0]


def _build_debate_spark(conn: sqlite3.Connection, seen_titles: set[str]) -> Dict[str, str]:
    candidates: List[Dict[str, str]] = []
    if not is_briefcase_standalone():
        try:
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                # Try Metis Portfolio active picks first
                try:
                    mp_rows = aconn.execute(
                        "SELECT symbol, side, thesis FROM metis_portfolio_positions WHERE status = 'open' ORDER BY id DESC LIMIT 4"
                    ).fetchall()
                    for r in mp_rows:
                        sym = str(r["symbol"]).upper()
                        side = str(r["side"]).lower()
                        topic = f"Challenge Metis's {side.upper()} pick {sym}: what breaks the thesis over the next 30 days?"
                        candidates.append({
                            "title": f"Debate Curveball: Challenge Metis on {sym} ({side.upper()})",
                            "body": f"Metis holds {sym} {side.upper()} in her paper book. Steelman the opposite side and find the flaw.",
                            "action_hash": f"#/metis?tab=debate&mode=stock&symbol={quote(sym)}&foil=contrarian&topic={quote(topic)}",
                        })
                except Exception:
                    pass
                # Also real holdings
                try:
                    h_rows = aconn.execute(
                        "SELECT symbol FROM portfolio_holdings WHERE shares > 0 ORDER BY symbol LIMIT 12"
                    ).fetchall()
                    for r in h_rows:
                        sym = str(r["symbol"]).upper()
                        topic = f"Play devil's advocate against owning {sym} at today's price."
                        candidates.append({
                            "title": f"Debate Curveball: Stress-Test {sym}",
                            "body": f"If you had to sell {sym} tomorrow morning and never look back, what's the sharpest bear case?",
                            "action_hash": f"#/metis?tab=debate&mode=stock&symbol={quote(sym)}&foil=contrarian&topic={quote(topic)}",
                        })
                except Exception:
                    pass
        except Exception:
            pass

    for title, body in _DEBATE_FALLBACKS:
        candidates.append({
            "title": title,
            "body": body,
            "action_hash": f"#/metis?tab=debate&mode=general&foil=contrarian&topic={quote(body)}",
        })

    fresh = [c for c in candidates if c["title"].lower() not in seen_titles]
    return random.choice(fresh or candidates)


def _build_hidden_gem_spark(conn: sqlite3.Connection, seen_titles: set[str]) -> Dict[str, str]:
    try:
        from ..apps.stocks.db import alpha_conn_for

        with alpha_conn_for(conn) as aconn:
            owned = {
                str(r[0]).upper()
                for r in aconn.execute("SELECT UPPER(symbol) FROM portfolio_holdings WHERE shares > 0").fetchall()
            }
            staged = set()
            try:
                staged = {
                    str(r[0]).upper()
                    for r in aconn.execute("SELECT UPPER(symbol) FROM prebuy_items").fetchall()
                }
            except Exception:
                pass
            rows = aconn.execute(
                """
                SELECT symbol, name, sector, price, composite_score, perf_3m, model_base_target, health_score
                FROM stocks
                WHERE is_benchmark = 0
                  AND COALESCE(universe_pack, '') != 'etfs'
                  AND price IS NOT NULL AND price > 5.0
                  AND composite_score IS NOT NULL
                ORDER BY composite_score DESC
                LIMIT 60
                """
            ).fetchall()
            gems = []
            for r in rows:
                sym = str(r["symbol"]).upper()
                if sym in owned or sym in staged:
                    continue
                title = f"Hidden Gem: {sym} ({str(r['sector'] or 'Equity')})"
                if title.lower() in seen_titles:
                    continue
                px = float(r["price"])
                comp = float(r["composite_score"] or 0)
                pt = float(r["model_base_target"]) if r["model_base_target"] else None
                pt_txt = f"Model PT ${pt:.2f} ({(pt - px) / px * 100:+.0f}%)." if (pt and pt > 0) else ""
                p3m = float(r["perf_3m"]) * 100 if r["perf_3m"] is not None else None
                p3m_txt = f" 3M move {p3m:+.1f}%." if p3m is not None else ""
                gems.append({
                    "title": title,
                    "body": f"{r['name'] or sym} quietly scores {comp:.1f}/100 at ${px:.2f} and isn't in your book or Antechamber. {pt_txt}{p3m_txt}".strip(),
                    "action_hash": f"#/stock/{quote(sym)}",
                })
            if gems:
                return random.choice(gems[:18])
    except Exception:
        pass
    return _build_curiosity_spark(seen_titles)


def _build_history_spark(seen_titles: set[str], ref_d: date) -> Dict[str, str]:
    key = (ref_d.month, ref_d.day)
    if key in _HISTORY_FALLBACKS:
        t, b = _HISTORY_FALLBACKS[key]
        if t.lower() not in seen_titles:
            return {"title": t, "body": b, "action_hash": f"#/metis?tab=debate&mode=general&foil=realist&topic={quote(t)}"}
    fresh = [(t, b) for t, b in _GENERAL_HISTORY_BANK if t.lower() not in seen_titles]
    t, b = random.choice(fresh or list(_GENERAL_HISTORY_BANK))
    return {"title": t, "body": b, "action_hash": f"#/metis?tab=debate&mode=general&foil=realist&topic={quote(t)}"}


def _build_riddle_spark(seen_titles: set[str]) -> Dict[str, str]:
    fresh = [(t, b) for t, b in _RIDDLE_BANK if t.lower() not in seen_titles]
    t, b = random.choice(fresh or list(_RIDDLE_BANK))
    return {"title": t, "body": b, "action_hash": f"#/metis?tab=debate&mode=general&foil=socratic&topic={quote(b)}"}


def _build_curiosity_spark(seen_titles: set[str]) -> Dict[str, str]:
    fresh = [(t, b) for t, b in _CURIOSITY_BANK if t.lower() not in seen_titles]
    t, b = random.choice(fresh or list(_CURIOSITY_BANK))
    return {"title": t, "body": b, "action_hash": f"#/metis?tab=debate&mode=general&foil=futurist&topic={quote(b)}"}


def _polish_with_local_llm(conn: sqlite3.Connection, flavor: str, seed: Dict[str, str], ref_d: date) -> Dict[str, str]:
    """Optionally sharpen Spark copy via local 5090 Ollama (skipped in tests / busy / offline)."""
    if os.environ.get("CREDENZA_TESTING") == "1":
        return seed
    cfg = get_metis_config(conn)
    if not cfg.get("local_llm_enabled", False):
        return seed
    if is_interactive_local_llm_busy():
        return seed
    prompt = (
        f"You are Metis, a witty, sharp Ancient-Greek-meets-modern-quant AI companion.\n"
        f"Today is {ref_d.isoformat()}. Flavor: {SPARK_FLAVOR_LABELS.get(flavor, flavor)}.\n"
        f"Rewrite or elevate this short brain-candy Spark nudge so it feels fresh, intriguing, and under 220 chars.\n"
        f"Preserve any ticker symbols and exact facts if this is a Hidden Gem or Debate Curveball.\n"
        f"Seed title: {seed['title']}\nSeed body: {seed['body']}\n\n"
        'Return strictly JSON: {"title": "<= 68 chars", "body": "<= 220 chars"}'
    )
    try:
        with background_local_llm_scope():
            parsed, _ = call_local_loaded_json(conn, prompt, temperature=0.8, timeout=20)
        if isinstance(parsed, dict):
            t = str(parsed.get("title") or "").strip()[:120]
            b = str(parsed.get("body") or "").strip()[:400]
            if t and b:
                return {**seed, "title": t, "body": b}
    except Exception as exc:
        logger.debug("Spark local LLM polish skipped: %s", exc)
    return seed


def generate_spark_nudge(
    conn: sqlite3.Connection,
    *,
    dedup_key: str,
    flavor: Optional[str] = None,
    now_utc: Optional[datetime] = None,
) -> Optional[Dict[str, Any]]:
    ensure_spark_tables(conn)
    et = _et_now(now_utc)
    seen_titles, _ = _recent_spark_history(conn, days=30)
    chosen = pick_next_spark_flavor(conn, preferred_flavor=flavor)

    if chosen == "spark_debate":
        seed = _build_debate_spark(conn, seen_titles)
    elif chosen == "spark_hidden_gem":
        seed = _build_hidden_gem_spark(conn, seen_titles)
    elif chosen == "spark_history":
        seed = _build_history_spark(seen_titles, et.date())
    elif chosen == "spark_riddle":
        seed = _build_riddle_spark(seen_titles)
    else:
        seed = _build_curiosity_spark(seen_titles)

    final = _polish_with_local_llm(conn, chosen, seed, et.date())
    return add_nudge_if_new(
        conn,
        dedup_key=dedup_key,
        category=chosen,
        severity="info",
        title=final["title"],
        body=final["body"],
        action_hash=final.get("action_hash") or "#/metis?tab=debate",
        delivered_channels="ui",
    )


def maybe_emit_spark_nudge(
    conn: sqlite3.Connection,
    *,
    now_utc: Optional[datetime] = None,
    quiet: bool = False,
) -> Optional[Dict[str, Any]]:
    if quiet:
        return None
    ensure_spark_tables(conn)
    et = _et_now(now_utc)
    today_et = et.date().isoformat()
    cur_min = et.hour * 60 + et.minute
    slots = daily_spark_slot_minutes(today_et, count=3)

    # Prevent bursty catch-up: enforce at least 150 min between automatic Sparks
    min_gap_iso = (
        (now_utc or datetime.now(timezone.utc)) - timedelta(minutes=150)
    ).isoformat()
    placeholders = ",".join("?" for _ in SPARK_FLAVORS)
    recent_auto = conn.execute(
        f"""
        SELECT 1 FROM metis_nudges
        WHERE category IN ({placeholders})
          AND dedup_key LIKE 'spark:%:slot%'
          AND created_at >= ?
        LIMIT 1
        """,
        (*SPARK_FLAVORS, min_gap_iso),
    ).fetchone()
    if recent_auto is not None:
        return None

    for idx, slot_min in enumerate(slots):
        if cur_min < slot_min:
            continue
        dedup = f"spark:{today_et}:slot{idx}"
        exists = conn.execute("SELECT 1 FROM metis_nudges WHERE dedup_key = ?", (dedup,)).fetchone()
        if exists is None:
            return generate_spark_nudge(conn, dedup_key=dedup, now_utc=now_utc)
    return None
