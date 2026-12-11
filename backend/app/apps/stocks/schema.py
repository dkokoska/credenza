from datetime import datetime, timedelta, timezone
import json
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from ...core.database import get_core_settings, register_schema_initializer


def compute_live_model_metrics(
    price: Any,
    bear_target: Any,
    base_target: Any,
) -> Tuple[Optional[float], Optional[float]]:
    """Compute live model_upside_pct and model_asymmetry_rr against current price."""
    try:
        px = float(price) if price is not None else None
        base = float(base_target) if base_target is not None else None
        bear = float(bear_target) if bear_target is not None else None
    except (TypeError, ValueError):
        return None, None

    if px is None or px <= 0 or base is None or base <= 0:
        return None, None

    upside = round((base - px) / px, 4)
    rr: Optional[float] = None
    if bear is not None and bear > 0:
        if base <= px:
            rr = 0.0
        elif px > bear:
            rr = round((base - px) / (px - bear), 2)
    return upside, rr


def format_model_pt_summary(
    cycle_risk_level: Optional[str],
    bear: Any,
    base: Any,
    bull: Any,
) -> Optional[str]:
    """Format canonical Model PT summary string, e.g. 'Model PT (Balanced): Bear $10.64 / Base $13.30 / Bull $16.11'."""
    def _f(v: Any) -> Optional[float]:
        if v is None:
            return None
        try:
            n = float(v)
            return n if n > 0 else None
        except (TypeError, ValueError):
            return None

    b_bear, b_base, b_bull = _f(bear), _f(base), _f(bull)
    if b_bear is None and b_base is None and b_bull is None:
        return None
    risk = (cycle_risk_level or "").strip()
    if risk == "Low":
        regime = "Growth-Led"
    elif risk in ("Elevated", "High"):
        regime = "Mid-Cycle Heavy"
    else:
        regime = "Balanced"
    fmt = lambda x: f"${x:,.2f}" if x is not None else "—"
    return f"Model PT ({regime}): Bear {fmt(b_bear)} / Base {fmt(b_base)} / Bull {fmt(b_bull)}"


DEFAULT_SETTINGS: Dict[str, Any] = {
    "weights": {
        "valuation": 30,
        "growth": 25,
        "health": 20,
        "technical": 25,
    },
    "thresholds": {
        "strong_buy": 80,
        "buy": 65,
        "hold": 45,
    },
    "refresh_interval_minutes": 15,
    "gemini_api_key": "",
    "portfolio_cash": 0.0,
    "portfolio_cash_apy_pct": 3.25,
}

DEFAULT_YOUTUBE_CHANNELS: List[tuple[str, str, str, str]] = [
    ("UCU66a5N2MXB58k5P5nmceJw", "Meet Kevin", "@MeetKevin", "Macro & Equities"),
    ("UCTr_aOQc1oX7r88J209U2hw", "Eurodollar University", "@EurodollarUniversity", "Macro & Rates"),
    ("UCRIQM-CUkxVazVPv980YZsw", "Steven Van Metre", "@StevenVanMetre", "Macro & Bonds"),
    ("UCASM0cgfkJxQ1ICmRilfHLw", "Patrick Boyle", "@PBoyle", "Macro & Markets"),
    ("UCFCEuCsyWP0YkP3CZ3Mr01Q", "The Plain Bagel", "@ThePlainBagel", "Fundamentals"),
    ("UCfCT7SSFEWyG4th9ZmaGYqQ", "Joseph Carlson", "@JosephCarlsonShow", "Quality & GARP"),
    ("UCLvnJL8htRR1T9cbSccaoVw", "Aswath Damodaran", "@AswathDamodaranonValuation", "Valuation"),
]


@register_schema_initializer
def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS stocks (
            symbol TEXT PRIMARY KEY,
            yahoo_symbol TEXT,
            name TEXT,
            sector TEXT,
            industry TEXT,
            is_benchmark INTEGER NOT NULL DEFAULT 0,
            in_watchlist INTEGER NOT NULL DEFAULT 1,
            price REAL,
            change REAL,
            change_pct REAL,
            volume REAL,
            avg_vol REAL,
            prev_close REAL,
            open_price REAL,
            day_low REAL,
            day_high REAL,
            week52_low REAL,
            week52_high REAL,
            market_cap REAL,
            pe_fwd REAL,
            peg_fwd REAL,
            price_to_cf REAL,
            eps_growth_fwd REAL,
            revenue_fwd REAL,
            ebitda_fwd REAL,
            eps_estimate REAL,
            eps_actual REAL,
            perf_3m REAL,
            perf_3y REAL,
            debt_to_fcf REAL,
            total_cash REAL,
            lt_debt_to_cap REAL,
            beta_24m REAL,
            insider_pct REAL,
            short_interest REAL,
            yield_ttm REAL,
            yield_fwd REAL,
            yield_4y_avg REAL,
            div_rate_ttm REAL,
            div_rate_fwd REAL,
            payout_ratio REAL,
            payout_4y_avg REAL,
            div_growth_3y REAL,
            div_growth_5y REAL,
            div_years_growth INTEGER,
            div_consecutive_years INTEGER,
            ex_div_date TEXT,
            payout_date TEXT,
            div_frequency TEXT,
            rsi_14 REAL,
            sma_20 REAL,
            sma_50 REAL,
            sma_200 REAL,
            ema_12 REAL,
            ema_26 REAL,
            macd REAL,
            macd_signal REAL,
            macd_hist REAL,
            composite_score REAL,
            valuation_score REAL,
            growth_score REAL,
            health_score REAL,
            technical_score REAL,
            signal_tier TEXT,
            score_breakdown_json TEXT,
            notes TEXT DEFAULT '',
            data_source TEXT DEFAULT 'snapshot',
            universe_pack TEXT DEFAULT 'sp500',
            next_earnings_date TEXT,
            model_bear_target REAL,
            model_base_target REAL,
            model_bull_target REAL,
            model_asymmetry_rr REAL,
            cycle_risk_level TEXT,
            durability_score INTEGER,
            model_updated_at TEXT,
            last_updated TEXT
        );

        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS screener_cache (
            symbol TEXT PRIMARY KEY,
            universe TEXT NOT NULL,
            data_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS score_history (
            symbol TEXT NOT NULL,
            date TEXT NOT NULL,
            composite_score REAL NOT NULL,
            price REAL,
            signal_tier TEXT,
            PRIMARY KEY (symbol, date)
        );

        CREATE TABLE IF NOT EXISTS youtube_channels (
            channel_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            handle TEXT,
            category TEXT NOT NULL DEFAULT 'Macro & Markets',
            added_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS youtube_analyses (
            video_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            channel_name TEXT,
            published_at TEXT,
            thumbnail_url TEXT,
            video_url TEXT NOT NULL,
            stance TEXT NOT NULL DEFAULT 'Neutral',
            summary TEXT NOT NULL DEFAULT '',
            thesis_json TEXT NOT NULL DEFAULT '[]',
            risks_json TEXT NOT NULL DEFAULT '[]',
            valuation_notes_json TEXT NOT NULL DEFAULT '[]',
            tickers_json TEXT NOT NULL DEFAULT '[]',
            transcript_excerpt TEXT,
            model_used TEXT,
            analyzed_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS ai_cache (
            cache_key TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            model_used TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS portfolio_holdings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT NOT NULL UNIQUE,
            shares REAL NOT NULL,
            avg_cost REAL NOT NULL,
            stop_loss REAL,
            price_target REAL,
            target_weight_pct REAL,
            notes TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS portfolio_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT,
            action TEXT NOT NULL,
            shares_delta REAL NOT NULL DEFAULT 0,
            price REAL,
            cash_delta REAL NOT NULL DEFAULT 0,
            realized_pnl REAL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS portfolio_snapshots (
            date TEXT PRIMARY KEY,
            total_value REAL NOT NULL,
            equities_value REAL NOT NULL,
            cash REAL NOT NULL,
            total_cost REAL NOT NULL,
            realized_pnl_cum REAL NOT NULL DEFAULT 0,
            weighted_score REAL,
            spy_close REAL,
            recorded_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_portfolio_tx_created ON portfolio_transactions(created_at DESC);

        CREATE TABLE IF NOT EXISTS prebuy_items (
            symbol TEXT PRIMARY KEY,
            stage TEXT NOT NULL DEFAULT 'ready',
            target_entry REAL,
            stop_loss REAL,
            price_target REAL,
            planned_amount REAL,
            notes TEXT NOT NULL DEFAULT '',
            tranches_filled INTEGER NOT NULL DEFAULT 0,
            initial_planned_amount REAL,
            added_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS prebuy_promote_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT NOT NULL,
            stage TEXT NOT NULL DEFAULT 'ready',
            staged_target_entry REAL,
            exec_price REAL NOT NULL,
            shares REAL NOT NULL,
            deployed_amount REAL NOT NULL,
            tranche_num INTEGER NOT NULL DEFAULT 1,
            kept_in_prebuy INTEGER NOT NULL DEFAULT 0,
            slippage_pct REAL,
            promoted_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_prebuy_promote_sym ON prebuy_promote_history(symbol, promoted_at DESC);

        CREATE TABLE IF NOT EXISTS endgame_plan (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            plan_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS endgame_scenarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            plan_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_stocks_watchlist ON stocks(in_watchlist, is_benchmark);
        CREATE INDEX IF NOT EXISTS idx_score_history_symbol_date ON score_history(symbol, date);
        """
    )

    cols = {r["name"] for r in conn.execute("PRAGMA table_info(stocks)").fetchall()}
    if "next_earnings_date" not in cols:
        conn.execute("ALTER TABLE stocks ADD COLUMN next_earnings_date TEXT")
    if "rs_vs_spy_3m" not in cols:
        conn.execute("ALTER TABLE stocks ADD COLUMN rs_vs_spy_3m REAL")
    if "bb_squeeze" not in cols:
        conn.execute("ALTER TABLE stocks ADD COLUMN bb_squeeze INTEGER DEFAULT 0")
    if "model_bear_target" not in cols:
        conn.execute("ALTER TABLE stocks ADD COLUMN model_bear_target REAL")
    if "model_base_target" not in cols:
        conn.execute("ALTER TABLE stocks ADD COLUMN model_base_target REAL")
    if "model_bull_target" not in cols:
        conn.execute("ALTER TABLE stocks ADD COLUMN model_bull_target REAL")
    if "model_asymmetry_rr" not in cols:
        conn.execute("ALTER TABLE stocks ADD COLUMN model_asymmetry_rr REAL")
    if "cycle_risk_level" not in cols:
        conn.execute("ALTER TABLE stocks ADD COLUMN cycle_risk_level TEXT")
    if "durability_score" not in cols:
        conn.execute("ALTER TABLE stocks ADD COLUMN durability_score INTEGER")
    if "model_updated_at" not in cols:
        conn.execute("ALTER TABLE stocks ADD COLUMN model_updated_at TEXT")
    if "universe_pack" not in cols:
        conn.execute("ALTER TABLE stocks ADD COLUMN universe_pack TEXT DEFAULT 'sp500'")

    ph_cols = {r["name"] for r in conn.execute("PRAGMA table_info(portfolio_holdings)").fetchall()}
    if "stop_loss" not in ph_cols:
        conn.execute("ALTER TABLE portfolio_holdings ADD COLUMN stop_loss REAL")
    if "price_target" not in ph_cols:
        conn.execute("ALTER TABLE portfolio_holdings ADD COLUMN price_target REAL")
    if "target_weight_pct" not in ph_cols:
        conn.execute("ALTER TABLE portfolio_holdings ADD COLUMN target_weight_pct REAL")
    if "created_at" not in ph_cols:
        conn.execute("ALTER TABLE portfolio_holdings ADD COLUMN created_at TEXT")
        conn.execute("UPDATE portfolio_holdings SET created_at = updated_at WHERE created_at IS NULL")

    pb_cols = {r["name"] for r in conn.execute("PRAGMA table_info(prebuy_items)").fetchall()}
    if "tranches_filled" not in pb_cols:
        conn.execute("ALTER TABLE prebuy_items ADD COLUMN tranches_filled INTEGER NOT NULL DEFAULT 0")
    if "initial_planned_amount" not in pb_cols:
        conn.execute("ALTER TABLE prebuy_items ADD COLUMN initial_planned_amount REAL")

    for key, val in DEFAULT_SETTINGS.items():
        conn.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
            (key, json.dumps(val)),
        )

    yt_count = conn.execute("SELECT COUNT(*) AS cnt FROM youtube_channels").fetchone()["cnt"]
    if yt_count == 0:
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.executemany(
            """
            INSERT OR IGNORE INTO youtube_channels (channel_id, name, handle, category, added_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            [(cid, name, handle, cat, now_iso) for cid, name, handle, cat in DEFAULT_YOUTUBE_CHANNELS],
        )

    # Ensure BTC-USD benchmark exists on already-seeded databases without blocking fresh lifespan seeding
    existing_stocks = conn.execute("SELECT COUNT(*) AS cnt FROM stocks").fetchone()["cnt"]
    if existing_stocks > 0 and "yahoo_symbol" in cols:
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT OR IGNORE INTO stocks (
                symbol, yahoo_symbol, name, is_benchmark, in_watchlist, notes, data_source, last_updated
            ) VALUES ('BTC-USD', 'BTC-USD', 'Bitcoin', 1, 0, '', 'sp500_seed', ?)
            """,
            (now_iso,),
        )


def get_settings(conn: sqlite3.Connection) -> Dict[str, Any]:
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    result = dict(DEFAULT_SETTINGS)
    for row in rows:
        try:
            result[row["key"]] = json.loads(row["value"])
        except Exception:
            result[row["key"]] = row["value"]

    core_cfg = get_core_settings(conn)
    core_key = str(core_cfg.get("gemini_api_key") or "").strip()
    if core_key:
        result["gemini_api_key"] = core_key
    return result


def save_settings(conn: sqlite3.Connection, payload: Dict[str, Any], commit: bool = True) -> Dict[str, Any]:
    for key in DEFAULT_SETTINGS:
        if key in payload and payload[key] is not None:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, json.dumps(payload[key])),
            )

    if "gemini_api_key" in payload and payload["gemini_api_key"] is not None:
        has_core = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'core_settings'"
        ).fetchone()
        if has_core is not None:
            conn.execute(
                "INSERT INTO core_settings (key, value) VALUES ('gemini_api_key', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (json.dumps(str(payload["gemini_api_key"])),),
            )

    if "refresh_interval_minutes" in payload and payload["refresh_interval_minutes"] is not None:
        has_core = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'core_settings'"
        ).fetchone()
        if has_core is not None:
            try:
                mins = max(1, int(payload["refresh_interval_minutes"]))
                sec = max(60, min(14400, mins * 60))
                core_cfg = get_core_settings(conn)
                intervals = dict(core_cfg.get("job_intervals_sec") or {})
                intervals["stocks_watchlist_refresh"] = sec
                conn.execute(
                    "INSERT INTO core_settings (key, value) VALUES ('job_intervals_sec', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (json.dumps(intervals),),
                )
            except Exception:
                pass

    if commit:
        conn.commit()
    return get_settings(conn)


def record_score_snapshot(
    conn: sqlite3.Connection,
    symbol: str,
    composite_score: Optional[float],
    price: Optional[float],
    signal_tier: Optional[str],
    snapshot_date: Optional[str] = None,
) -> None:
    if composite_score is None:
        return
    snap_date = snapshot_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    conn.execute(
        """
        INSERT INTO score_history (symbol, date, composite_score, price, signal_tier)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(symbol, date) DO UPDATE SET
            composite_score = excluded.composite_score,
            price = excluded.price,
            signal_tier = excluded.signal_tier
        """,
        (symbol.upper(), snap_date, float(composite_score), price, signal_tier),
    )


def get_score_history(
    conn: sqlite3.Connection,
    symbol: str,
    limit: int = 30,
) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT date, composite_score, price, signal_tier
        FROM score_history
        WHERE symbol = ?
        ORDER BY date DESC
        LIMIT ?
        """,
        (symbol.upper(), limit),
    ).fetchall()
    return [dict(r) for r in reversed(rows)]


def get_score_deltas_7d(conn: sqlite3.Connection) -> Dict[str, float]:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=10)).strftime("%Y-%m-%d")
    rows = conn.execute(
        """
        SELECT symbol, date, composite_score
        FROM score_history
        WHERE date >= ?
        ORDER BY symbol ASC, date ASC
        """,
        (cutoff,),
    ).fetchall()

    grouped: Dict[str, List[float]] = {}
    for r in rows:
        grouped.setdefault(r["symbol"], []).append(float(r["composite_score"]))

    deltas: Dict[str, float] = {}
    for sym, scores in grouped.items():
        if len(scores) >= 2:
            deltas[sym] = round(scores[-1] - scores[0], 1)
    return deltas


def get_cached_memo_ratings(conn: sqlite3.Connection) -> Dict[str, Dict[str, Any]]:
    """Batch-load cached AI Investment Memo ratings keyed by uppercase ticker symbol."""
    try:
        rows = conn.execute(
            "SELECT cache_key, payload_json, created_at FROM ai_cache WHERE cache_key LIKE 'memo:%'"
        ).fetchall()
    except sqlite3.OperationalError:
        return {}

    out: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        key = str(r["cache_key"] or "")
        sym = key[5:].strip().upper()
        if not sym:
            continue
        try:
            parsed = json.loads(r["payload_json"])
        except Exception:
            continue
        if not isinstance(parsed, dict):
            continue
        out[sym] = {
            "ai_verdict": parsed.get("verdict"),
            "ai_conviction": parsed.get("conviction"),
            "ai_memo_at": parsed.get("generated_at") or r["created_at"],
            "executive_summary": parsed.get("executive_summary") or "",
            "bull_case": parsed.get("bull_case") or [],
            "bear_case": parsed.get("bear_case") or [],
        }
    return out
