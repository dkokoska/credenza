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
    "scoring_rules": {
        "sector_relative_valuation": True,
        "sector_relative_blend": 0.5,
        "pt_alignment_enabled": True,
        "pt_alignment_max_pts": 5.0,
        "macro_tilt_enabled": True,
        "macro_tilt_max_pts": 3.0,
        "falling_knife_guard_enabled": True,
        "falling_knife_penalty_pts": 4.0,
    },
    "refresh_interval_minutes": 15,
    "gemini_api_key": "",
    "portfolio_cash": 0.0,
    "portfolio_cash_apy_pct": 3.25,
    "guardrails": {
        "max_position_pct": 15.0,
        "min_cash_buffer_usd": 0.0,
        "min_rr": 1.5,
        "endgame_cash_months": 24,
        "endgame_irmaa_cliff_usd": 212000.0,
    },
    "investor_profile": {
        "permanent_cash_buffer_usd": 250000.0,
        "max_sector_weight_pct": 35.0,
        "target_beta_min": 0.85,
        "target_beta_max": 1.15,
        "min_upside_to_base_pct": 18.0,
        "min_asymmetry_rr": 1.75,
        "max_holdings": 19,
        "max_core_weight_pct": 15.0,
        "max_swing_weight_pct": 6.0,
        "min_position_weight_pct": 2.0,
        "cash_buffer_flexible": True,
        "entry_pacing_style": "opportunistic_conviction",
        "no_fly_exclusions": [
            "No Chinese ADRs / high-geopolitical-delisting-risk foreign stocks",
        ],
        "playbook_rules": [],
    },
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
            model_pt_is_custom INTEGER NOT NULL DEFAULT 0,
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
            model_base_target REAL,
            PRIMARY KEY (symbol, date)
        );

        CREATE TABLE IF NOT EXISTS price_target_history (
            symbol TEXT NOT NULL,
            date TEXT NOT NULL,
            price REAL,
            bear_target REAL,
            base_target REAL,
            bull_target REAL,
            weighting_regime TEXT,
            confidence TEXT,
            discount_rate REAL,
            signal_alignment TEXT,
            recorded_at TEXT NOT NULL,
            PRIMARY KEY (symbol, date)
        );
        CREATE INDEX IF NOT EXISTS idx_pt_history_symbol_date ON price_target_history(symbol, date);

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
            sleeve TEXT NOT NULL DEFAULT 'core',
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
            exit_tag TEXT NOT NULL DEFAULT '',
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
            sleeve TEXT NOT NULL DEFAULT 'core',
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

        CREATE TABLE IF NOT EXISTS stock_company_profiles (
            symbol TEXT PRIMARY KEY,
            profile_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS alpha_academy_guides (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slug TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            track TEXT NOT NULL,
            level TEXT NOT NULL DEFAULT 'Foundations',
            difficulty TEXT NOT NULL DEFAULT 'Beginner',
            read_minutes INTEGER NOT NULL DEFAULT 4,
            summary TEXT NOT NULL DEFAULT '',
            formula TEXT NOT NULL DEFAULT '',
            healthy_range TEXT NOT NULL DEFAULT '',
            metric_keys_json TEXT NOT NULL DEFAULT '[]',
            steps_json TEXT NOT NULL DEFAULT '[]',
            red_flags_json TEXT NOT NULL DEFAULT '[]',
            keywords_json TEXT NOT NULL DEFAULT '[]',
            favorite INTEGER NOT NULL DEFAULT 0,
            is_builtin INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS alpha_academy_walkthrough_cache (
            symbol TEXT PRIMARY KEY,
            walkthrough_json TEXT NOT NULL,
            model TEXT NOT NULL DEFAULT '',
            generated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS scoring_settings_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            changed_at TEXT NOT NULL,
            preset_label TEXT NOT NULL DEFAULT 'Custom',
            weights_json TEXT NOT NULL,
            thresholds_json TEXT NOT NULL,
            refresh_interval_minutes INTEGER NOT NULL DEFAULT 15,
            summary TEXT NOT NULL DEFAULT '',
            rescored_count INTEGER NOT NULL DEFAULT 0,
            tier_counts_json TEXT NOT NULL DEFAULT '{}',
            avg_score REAL,
            scoring_rules_json TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_scoring_settings_history_at
            ON scoring_settings_history(changed_at DESC, id DESC);

        CREATE TABLE IF NOT EXISTS custom_price_targets (
            symbol TEXT PRIMARY KEY,
            updated_at TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            raw_pt REAL,
            final_base_pt REAL NOT NULL,
            bear_pt REAL NOT NULL,
            bull_pt REAL NOT NULL,
            asymmetry_rr REAL,
            override_group TEXT,
            cyclical_haircut_pct REAL NOT NULL DEFAULT 0,
            mos_discount_pct REAL NOT NULL DEFAULT 0,
            haircut_note TEXT NOT NULL DEFAULT '',
            thesis_note TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS macro_regime_history (
            market_date_et TEXT PRIMARY KEY,
            captured_at TEXT NOT NULL,
            composite_score INTEGER NOT NULL,
            quadrant TEXT NOT NULL,
            drift_target TEXT,
            regime_label TEXT NOT NULL,
            liquidity_score INTEGER,
            credit_score INTEGER,
            growth_score INTEGER,
            positioning_score INTEGER,
            cross_asset_score INTEGER,
            payload_json TEXT NOT NULL DEFAULT '{}'
        );

        CREATE TABLE IF NOT EXISTS signal_ledger (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            symbol TEXT NOT NULL,
            signal_date TEXT NOT NULL,
            action TEXT NOT NULL,
            direction TEXT NOT NULL DEFAULT 'long',
            conviction TEXT NOT NULL DEFAULT 'Medium',
            lens TEXT NOT NULL DEFAULT 'balanced',
            entry_price REAL,
            stop_loss REAL,
            target_price REAL,
            rationale TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE(source, symbol, signal_date, lens)
        );
        CREATE INDEX IF NOT EXISTS idx_signal_ledger_symbol_date ON signal_ledger(symbol, signal_date DESC);

        CREATE TABLE IF NOT EXISTS investment_theses (
            symbol TEXT PRIMARY KEY,
            entry_price REAL,
            opened_at TEXT NOT NULL,
            thesis_summary TEXT NOT NULL DEFAULT '',
            assumptions_json TEXT NOT NULL DEFAULT '[]',
            invalidation_rule TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active',
            last_reviewed_at TEXT,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS thesis_checkpoints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT NOT NULL,
            horizon TEXT NOT NULL,
            review_date TEXT NOT NULL,
            price_at_review REAL,
            return_since_entry_pct REAL,
            verdict TEXT NOT NULL DEFAULT 'Intact',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_thesis_checkpoints_sym ON thesis_checkpoints(symbol, review_date DESC);
        """
    )

    sh_cols = {r["name"] for r in conn.execute("PRAGMA table_info(score_history)").fetchall()}
    if "model_base_target" not in sh_cols:
        conn.execute("ALTER TABLE score_history ADD COLUMN model_base_target REAL")

    ssh_cols = {r["name"] for r in conn.execute("PRAGMA table_info(scoring_settings_history)").fetchall()}
    if "scoring_rules_json" not in ssh_cols:
        conn.execute("ALTER TABLE scoring_settings_history ADD COLUMN scoring_rules_json TEXT")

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
    if "model_pt_is_custom" not in cols:
        conn.execute("ALTER TABLE stocks ADD COLUMN model_pt_is_custom INTEGER NOT NULL DEFAULT 0")
    if "universe_pack" not in cols:
        conn.execute("ALTER TABLE stocks ADD COLUMN universe_pack TEXT DEFAULT 'sp500'")

    ph_cols = {r["name"] for r in conn.execute("PRAGMA table_info(portfolio_holdings)").fetchall()}
    if "stop_loss" not in ph_cols:
        conn.execute("ALTER TABLE portfolio_holdings ADD COLUMN stop_loss REAL")
    if "price_target" not in ph_cols:
        conn.execute("ALTER TABLE portfolio_holdings ADD COLUMN price_target REAL")
    if "target_weight_pct" not in ph_cols:
        conn.execute("ALTER TABLE portfolio_holdings ADD COLUMN target_weight_pct REAL")
    if "sleeve" not in ph_cols:
        conn.execute("ALTER TABLE portfolio_holdings ADD COLUMN sleeve TEXT NOT NULL DEFAULT 'core'")
    if "created_at" not in ph_cols:
        conn.execute("ALTER TABLE portfolio_holdings ADD COLUMN created_at TEXT")
        conn.execute("UPDATE portfolio_holdings SET created_at = updated_at WHERE created_at IS NULL")

    ptx_cols = {r["name"] for r in conn.execute("PRAGMA table_info(portfolio_transactions)").fetchall()}
    if "exit_tag" not in ptx_cols:
        conn.execute("ALTER TABLE portfolio_transactions ADD COLUMN exit_tag TEXT NOT NULL DEFAULT ''")

    pb_cols = {r["name"] for r in conn.execute("PRAGMA table_info(prebuy_items)").fetchall()}
    if "tranches_filled" not in pb_cols:
        conn.execute("ALTER TABLE prebuy_items ADD COLUMN tranches_filled INTEGER NOT NULL DEFAULT 0")
    if "initial_planned_amount" not in pb_cols:
        conn.execute("ALTER TABLE prebuy_items ADD COLUMN initial_planned_amount REAL")
    if "sleeve" not in pb_cols:
        conn.execute("ALTER TABLE prebuy_items ADD COLUMN sleeve TEXT NOT NULL DEFAULT 'core'")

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

    # Ensure core macro benchmark tickers exist on already-seeded databases without blocking fresh lifespan seeding
    existing_stocks = conn.execute("SELECT COUNT(*) AS cnt FROM stocks").fetchone()["cnt"]
    if existing_stocks > 0 and "yahoo_symbol" in cols:
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.executemany(
            """
            INSERT OR IGNORE INTO stocks (
                symbol, yahoo_symbol, name, is_benchmark, in_watchlist, notes, data_source, last_updated
            ) VALUES (?, ?, ?, 1, 0, '', 'sp500_seed', ?)
            """,
            [
                ("SPX:IND", "^GSPC", "S&P 500", now_iso),
                ("BTC-USD", "BTC-USD", "Bitcoin", now_iso),
                ("GC=F", "GC=F", "Gold", now_iso),
                ("CL=F", "CL=F", "WTI Crude Oil", now_iso),
            ],
        )

    from .metis_portfolio import ensure_metis_portfolio_tables

    ensure_metis_portfolio_tables(conn)


def get_settings(conn: sqlite3.Connection) -> Dict[str, Any]:
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    result = dict(DEFAULT_SETTINGS)
    for row in rows:
        try:
            result[row["key"]] = json.loads(row["value"])
        except Exception:
            result[row["key"]] = row["value"]

    raw_gr = result.get("guardrails")
    merged_gr = dict(DEFAULT_SETTINGS["guardrails"])
    if isinstance(raw_gr, dict):
        for k, v in raw_gr.items():
            if k in merged_gr and v is not None:
                merged_gr[k] = v
    result["guardrails"] = merged_gr

    raw_prof = result.get("investor_profile")
    merged_prof = {
        **DEFAULT_SETTINGS["investor_profile"],
        "playbook_rules": list(DEFAULT_SETTINGS["investor_profile"]["playbook_rules"]),
        "no_fly_exclusions": list(DEFAULT_SETTINGS["investor_profile"]["no_fly_exclusions"]),
    }
    if isinstance(raw_prof, dict):
        for k, v in raw_prof.items():
            if k in merged_prof and v is not None:
                if k in ("playbook_rules", "no_fly_exclusions") and isinstance(v, list):
                    merged_prof[k] = list(v)
                else:
                    merged_prof[k] = v
    result["investor_profile"] = merged_prof

    raw_sr = result.get("scoring_rules")
    merged_sr = dict(DEFAULT_SETTINGS["scoring_rules"])
    if isinstance(raw_sr, dict):
        for k, v in raw_sr.items():
            if k in merged_sr and v is not None:
                merged_sr[k] = v
    result["scoring_rules"] = merged_sr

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
        else:
            from ...core import database as _core_db

            core_conn = _core_db.get_connection()
            try:
                if core_conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'core_settings'"
                ).fetchone() is not None:
                    core_conn.execute(
                        "INSERT INTO core_settings (key, value) VALUES ('gemini_api_key', ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                        (json.dumps(str(payload["gemini_api_key"])),),
                    )
                    core_conn.commit()
            finally:
                core_conn.close()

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
        else:
            from ...core import database as _core_db

            core_conn = _core_db.get_connection()
            try:
                if core_conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'core_settings'"
                ).fetchone() is not None:
                    mins = max(1, int(payload["refresh_interval_minutes"]))
                    sec = max(60, min(14400, mins * 60))
                    core_cfg = get_core_settings(core_conn)
                    intervals = dict(core_cfg.get("job_intervals_sec") or {})
                    intervals["stocks_watchlist_refresh"] = sec
                    core_conn.execute(
                        "INSERT INTO core_settings (key, value) VALUES ('job_intervals_sec', ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                        (json.dumps(intervals),),
                    )
                    core_conn.commit()
            except Exception:
                pass
            finally:
                core_conn.close()

    if commit:
        conn.commit()
    return get_settings(conn)


SCORING_PRESETS: Tuple[Tuple[str, Tuple[int, int, int, int]], ...] = (
    ("Balanced GARP", (30, 25, 20, 25)),
    ("Value Focus", (45, 15, 25, 15)),
    ("Growth & Momentum", (15, 45, 15, 25)),
)
_SIGNAL_TIERS = ("Strong Buy", "Buy", "Hold / Watch", "Caution")


def _fmt_clean_num(val: Any) -> str:
    try:
        num = float(val)
    except (TypeError, ValueError):
        return str(val or 0)
    if abs(num - round(num)) < 0.05:
        return str(int(round(num)))
    return f"{num:.1f}"


def detect_scoring_preset(weights: Optional[Dict[str, Any]]) -> str:
    if not isinstance(weights, dict):
        return "Custom"
    try:
        tup = (
            int(round(float(weights.get("valuation", 0)))),
            int(round(float(weights.get("growth", 0)))),
            int(round(float(weights.get("health", 0)))),
            int(round(float(weights.get("technical", 0)))),
        )
    except (TypeError, ValueError):
        return "Custom"
    for label, target in SCORING_PRESETS:
        if tup == target:
            return label
    return "Custom"


def _query_scored_universe_stats(conn: sqlite3.Connection) -> Dict[str, Any]:
    totals = conn.execute(
        """
        SELECT
            COUNT(*) AS total_tracked,
            COUNT(composite_score) AS scored_count,
            ROUND(AVG(composite_score), 1) AS avg_score,
            MAX(CASE WHEN composite_score IS NOT NULL THEN last_updated ELSE NULL END) AS last_scored_at
        FROM stocks
        WHERE is_benchmark = 0
        """
    ).fetchone()

    tier_counts: Dict[str, int] = {tier: 0 for tier in _SIGNAL_TIERS}
    tier_rows = conn.execute(
        """
        SELECT signal_tier, COUNT(*) AS cnt
        FROM stocks
        WHERE is_benchmark = 0 AND composite_score IS NOT NULL AND signal_tier IS NOT NULL
        GROUP BY signal_tier
        """
    ).fetchall()
    for tr in tier_rows:
        tname = str(tr["signal_tier"] or "")
        if tname in tier_counts:
            tier_counts[tname] = int(tr["cnt"] or 0)

    top_rows = conn.execute(
        """
        SELECT symbol, name, ROUND(composite_score, 1) AS composite_score, COALESCE(signal_tier, 'Hold / Watch') AS signal_tier, price
        FROM stocks
        WHERE is_benchmark = 0 AND composite_score IS NOT NULL
        ORDER BY composite_score DESC, symbol ASC
        LIMIT 5
        """
    ).fetchall()

    return {
        "total_tracked": int(totals["total_tracked"] or 0) if totals else 0,
        "scored_count": int(totals["scored_count"] or 0) if totals else 0,
        "avg_score": float(totals["avg_score"]) if totals and totals["avg_score"] is not None else None,
        "last_scored_at": str(totals["last_scored_at"]) if totals and totals["last_scored_at"] else None,
        "tier_counts": tier_counts,
        "top_stocks": [
            {
                "symbol": str(r["symbol"]),
                "name": str(r["name"] or ""),
                "composite_score": float(r["composite_score"] or 0.0),
                "signal_tier": str(r["signal_tier"] or "Hold / Watch"),
                "price": float(r["price"]) if r["price"] is not None else None,
            }
            for r in top_rows
        ],
    }


def list_scoring_settings_history(conn: sqlite3.Connection, limit: int = 20) -> List[Dict[str, Any]]:
    lim = max(1, min(50, int(limit)))
    rows = conn.execute(
        """
        SELECT id, changed_at, preset_label, weights_json, thresholds_json,
               refresh_interval_minutes, summary, rescored_count, tier_counts_json, avg_score,
               scoring_rules_json
        FROM scoring_settings_history
        ORDER BY id DESC
        LIMIT ?
        """,
        (lim,),
    ).fetchall()
    out: List[Dict[str, Any]] = []
    for r in rows:
        try:
            weights = json.loads(r["weights_json"] or "{}")
        except Exception:
            weights = dict(DEFAULT_SETTINGS["weights"])
        try:
            thresholds = json.loads(r["thresholds_json"] or "{}")
        except Exception:
            thresholds = dict(DEFAULT_SETTINGS["thresholds"])
        scoring_rules = dict(DEFAULT_SETTINGS["scoring_rules"])
        try:
            if r["scoring_rules_json"]:
                raw_sr = json.loads(r["scoring_rules_json"])
                if isinstance(raw_sr, dict):
                    for k, v in raw_sr.items():
                        if k in scoring_rules and v is not None:
                            scoring_rules[k] = v
        except Exception:
            pass
        try:
            raw_tc = json.loads(r["tier_counts_json"] or "{}")
        except Exception:
            raw_tc = {}
        tier_counts = {tier: int(raw_tc.get(tier, 0) or 0) for tier in _SIGNAL_TIERS}
        out.append(
            {
                "id": int(r["id"]),
                "changed_at": str(r["changed_at"] or ""),
                "preset_label": str(r["preset_label"] or "Custom"),
                "weights": weights,
                "thresholds": thresholds,
                "scoring_rules": scoring_rules,
                "refresh_interval_minutes": int(r["refresh_interval_minutes"] or 15),
                "summary": str(r["summary"] or ""),
                "rescored_count": int(r["rescored_count"] or 0),
                "tier_counts": tier_counts,
                "avg_score": float(r["avg_score"]) if r["avg_score"] is not None else None,
            }
        )
    return out


def record_scoring_settings_change(
    conn: sqlite3.Connection,
    prev_cfg: Dict[str, Any],
    new_cfg: Dict[str, Any],
    rescored_count: int,
) -> Dict[str, Any]:
    prev_w = prev_cfg.get("weights") or dict(DEFAULT_SETTINGS["weights"])
    new_w = new_cfg.get("weights") or dict(DEFAULT_SETTINGS["weights"])
    prev_t = prev_cfg.get("thresholds") or dict(DEFAULT_SETTINGS["thresholds"])
    new_t = new_cfg.get("thresholds") or dict(DEFAULT_SETTINGS["thresholds"])
    prev_sr = {**DEFAULT_SETTINGS["scoring_rules"], **(prev_cfg.get("scoring_rules") or {})}
    new_sr = {**DEFAULT_SETTINGS["scoring_rules"], **(new_cfg.get("scoring_rules") or {})}

    diffs: List[str] = []
    for key, label in (
        ("valuation", "Val"),
        ("growth", "Growth"),
        ("health", "Health"),
        ("technical", "Tech"),
    ):
        a = _fmt_clean_num(prev_w.get(key, 0))
        b = _fmt_clean_num(new_w.get(key, 0))
        if a != b:
            diffs.append(f"{label} {a}% → {b}%")

    for key, label in (
        ("strong_buy", "Strong Buy"),
        ("buy", "Buy"),
        ("hold", "Hold"),
    ):
        a = _fmt_clean_num(prev_t.get(key, 0))
        b = _fmt_clean_num(new_t.get(key, 0))
        if a != b:
            diffs.append(f"{label} {a} → {b}")

    if bool(prev_sr.get("sector_relative_valuation")) != bool(new_sr.get("sector_relative_valuation")) or float(prev_sr.get("sector_relative_blend") or 0) != float(new_sr.get("sector_relative_blend") or 0):
        state = f"ON ({int(round(float(new_sr.get('sector_relative_blend') or 0) * 100))}%)" if new_sr.get("sector_relative_valuation") else "OFF"
        diffs.append(f"Sector-Rel Val {state}")
    if bool(prev_sr.get("pt_alignment_enabled")) != bool(new_sr.get("pt_alignment_enabled")) or float(prev_sr.get("pt_alignment_max_pts") or 0) != float(new_sr.get("pt_alignment_max_pts") or 0):
        state = f"±{_fmt_clean_num(new_sr.get('pt_alignment_max_pts', 5))}" if new_sr.get("pt_alignment_enabled") else "OFF"
        diffs.append(f"PT Align {state}")
    if bool(prev_sr.get("macro_tilt_enabled")) != bool(new_sr.get("macro_tilt_enabled")) or float(prev_sr.get("macro_tilt_max_pts") or 0) != float(new_sr.get("macro_tilt_max_pts") or 0):
        state = f"±{_fmt_clean_num(new_sr.get('macro_tilt_max_pts', 3))}" if new_sr.get("macro_tilt_enabled") else "OFF"
        diffs.append(f"Macro Tilt {state}")
    if bool(prev_sr.get("falling_knife_guard_enabled")) != bool(new_sr.get("falling_knife_guard_enabled")) or float(prev_sr.get("falling_knife_penalty_pts") or 0) != float(new_sr.get("falling_knife_penalty_pts") or 0):
        state = f"-{_fmt_clean_num(new_sr.get('falling_knife_penalty_pts', 4))}" if new_sr.get("falling_knife_guard_enabled") else "OFF"
        diffs.append(f"Knife Guard {state}")

    prev_int = int(prev_cfg.get("refresh_interval_minutes") or 15)
    new_int = int(new_cfg.get("refresh_interval_minutes") or 15)
    if prev_int != new_int:
        diffs.append(f"Interval {prev_int}m → {new_int}m")

    summary = " · ".join(diffs) if diffs else "Rescored with current settings"
    preset_label = detect_scoring_preset(new_w)
    stats = _query_scored_universe_stats(conn)
    changed_at = datetime.now(timezone.utc).isoformat()

    cur = conn.execute(
        """
        INSERT INTO scoring_settings_history (
            changed_at, preset_label, weights_json, thresholds_json,
            refresh_interval_minutes, summary, rescored_count, tier_counts_json, avg_score,
            scoring_rules_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            changed_at,
            preset_label,
            json.dumps(new_w),
            json.dumps(new_t),
            new_int,
            summary,
            int(rescored_count),
            json.dumps(stats["tier_counts"]),
            stats["avg_score"],
            json.dumps(new_sr),
        ),
    )
    row_id = int(cur.lastrowid or 0)
    conn.execute(
        """
        DELETE FROM scoring_settings_history
        WHERE id NOT IN (
            SELECT id FROM scoring_settings_history ORDER BY id DESC LIMIT 50
        )
        """
    )
    conn.commit()
    return {
        "id": row_id,
        "changed_at": changed_at,
        "preset_label": preset_label,
        "weights": new_w,
        "thresholds": new_t,
        "scoring_rules": new_sr,
        "refresh_interval_minutes": new_int,
        "summary": summary,
        "rescored_count": int(rescored_count),
        "tier_counts": stats["tier_counts"],
        "avg_score": stats["avg_score"],
    }


def get_scoring_overview(conn: sqlite3.Connection, limit: int = 20) -> Dict[str, Any]:
    cfg = get_settings(conn)
    stats = _query_scored_universe_stats(conn)
    history = list_scoring_settings_history(conn, limit=limit)
    weights = cfg.get("weights") or dict(DEFAULT_SETTINGS["weights"])
    thresholds = cfg.get("thresholds") or dict(DEFAULT_SETTINGS["thresholds"])
    scoring_rules = {**DEFAULT_SETTINGS["scoring_rules"], **(cfg.get("scoring_rules") or {})}
    return {
        "current": {
            "preset_label": detect_scoring_preset(weights),
            "weights": weights,
            "thresholds": thresholds,
            "scoring_rules": scoring_rules,
            "refresh_interval_minutes": int(cfg.get("refresh_interval_minutes") or 15),
            "total_tracked": stats["total_tracked"],
            "scored_count": stats["scored_count"],
            "avg_score": stats["avg_score"],
            "tier_counts": stats["tier_counts"],
            "top_stocks": stats["top_stocks"],
            "last_scored_at": stats["last_scored_at"],
            "last_changed_at": history[0]["changed_at"] if history else None,
        },
        "history": history,
    }


def _default_eastern_trading_date() -> str:
    from datetime import timedelta

    now_utc = datetime.now(timezone.utc)
    try:
        from zoneinfo import ZoneInfo

        et_tz: Any = ZoneInfo("America/New_York")
    except Exception:
        yr = now_utc.year
        mar_first_wday = datetime(yr, 3, 1, tzinfo=timezone.utc).weekday()
        dst_start_day = 1 + (6 - mar_first_wday) % 7 + 7
        nov_first_wday = datetime(yr, 11, 1, tzinfo=timezone.utc).weekday()
        dst_end_day = 1 + (6 - nov_first_wday) % 7
        dst_start = datetime(yr, 3, dst_start_day, 7, 0, tzinfo=timezone.utc)
        dst_end = datetime(yr, 11, dst_end_day, 6, 0, tzinfo=timezone.utc)
        et_tz = timezone(timedelta(hours=-4 if dst_start <= now_utc < dst_end else -5))
    now_et = now_utc.astimezone(et_tz)
    d = now_et.date()
    wday = d.weekday()
    if wday == 5:
        d = d - timedelta(days=1)
    elif wday == 6:
        d = d - timedelta(days=2)
    elif (now_et.hour, now_et.minute) < (9, 30):
        d = d - timedelta(days=3 if wday == 0 else 1)
    return d.isoformat()


def record_score_snapshot(
    conn: sqlite3.Connection,
    symbol: str,
    composite_score: Optional[float],
    price: Optional[float],
    signal_tier: Optional[str],
    snapshot_date: Optional[str] = None,
    model_base_target: Optional[float] = None,
) -> None:
    if composite_score is None:
        return
    sym = symbol.upper()
    snap_date = snapshot_date or _default_eastern_trading_date()
    if model_base_target is None:
        try:
            row = conn.execute(
                "SELECT model_base_target FROM stocks WHERE symbol = ?",
                (sym,),
            ).fetchone()
            if row and row["model_base_target"] is not None:
                model_base_target = float(row["model_base_target"])
        except Exception:
            model_base_target = None
    conn.execute(
        """
        INSERT INTO score_history (symbol, date, composite_score, price, signal_tier, model_base_target)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(symbol, date) DO UPDATE SET
            composite_score = excluded.composite_score,
            price = excluded.price,
            signal_tier = excluded.signal_tier,
            model_base_target = COALESCE(excluded.model_base_target, score_history.model_base_target)
        """,
        (sym, snap_date, float(composite_score), price, signal_tier, model_base_target),
    )


def get_score_history(
    conn: sqlite3.Connection,
    symbol: str,
    limit: int = 30,
) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT date, composite_score, price, signal_tier, model_base_target
        FROM score_history
        WHERE symbol = ?
        ORDER BY date DESC
        LIMIT ?
        """,
        (symbol.upper(), limit),
    ).fetchall()
    return [dict(r) for r in reversed(rows)]


def record_price_target_snapshot(
    conn: sqlite3.Connection,
    symbol: str,
    price_target: Optional[Dict[str, Any]],
    snapshot_date: Optional[str] = None,
) -> None:
    if not price_target:
        return
    sym = symbol.strip().upper()
    if not sym:
        return
    base = price_target.get("base_target")
    if base is None:
        return
    now_iso = datetime.now(timezone.utc).isoformat()
    snap_date = snapshot_date or now_iso[:10]
    try:
        conn.execute(
            """
            INSERT INTO price_target_history (
                symbol, date, price, bear_target, base_target, bull_target,
                weighting_regime, confidence, discount_rate, signal_alignment, recorded_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(symbol, date) DO UPDATE SET
                price = excluded.price,
                bear_target = excluded.bear_target,
                base_target = excluded.base_target,
                bull_target = excluded.bull_target,
                weighting_regime = excluded.weighting_regime,
                confidence = excluded.confidence,
                discount_rate = excluded.discount_rate,
                signal_alignment = excluded.signal_alignment,
                recorded_at = excluded.recorded_at
            """,
            (
                sym,
                snap_date,
                price_target.get("current_price"),
                price_target.get("bear_target"),
                base,
                price_target.get("bull_target"),
                price_target.get("weighting_regime"),
                price_target.get("confidence"),
                price_target.get("discount_rate"),
                price_target.get("signal_alignment"),
                now_iso,
            ),
        )
        conn.execute(
            """
            UPDATE score_history
            SET model_base_target = ?
            WHERE symbol = ? AND date = ?
            """,
            (base, sym, snap_date),
        )
    except Exception:
        pass


def get_price_target_history(
    conn: sqlite3.Connection,
    symbol: str,
    limit: int = 60,
) -> List[Dict[str, Any]]:
    try:
        rows = conn.execute(
            """
            SELECT date, price, bear_target, base_target, bull_target,
                   weighting_regime, confidence, discount_rate, signal_alignment
            FROM price_target_history
            WHERE symbol = ?
            ORDER BY date DESC
            LIMIT ?
            """,
            (symbol.strip().upper(), limit),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]
    except Exception:
        return []


def get_price_target_calibration(
    conn: sqlite3.Connection,
    min_age_days: int = 30,
) -> Dict[str, Any]:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=max(1, int(min_age_days)))).strftime("%Y-%m-%d")
    empty = {
        "min_age_days": max(1, int(min_age_days)),
        "cutoff_date": cutoff,
        "evaluated_count": 0,
        "within_band_pct": None,
        "hit_base_pct": None,
        "avg_implied_upside_pct": None,
        "avg_realized_return_pct": None,
        "by_regime": [],
    }
    try:
        rows = conn.execute(
            """
            SELECT h.symbol, h.date, h.price AS start_price,
                   h.bear_target, h.base_target, h.bull_target,
                   h.weighting_regime, s.price AS current_price
            FROM price_target_history h
            JOIN stocks s ON s.symbol = h.symbol
            WHERE h.date <= ?
              AND h.price IS NOT NULL AND h.price > 0
              AND h.base_target IS NOT NULL AND h.base_target > 0
              AND s.price IS NOT NULL AND s.price > 0
            ORDER BY h.symbol ASC, h.date DESC
            """,
            (cutoff,),
        ).fetchall()
    except Exception:
        return empty

    seen_syms = set()
    evaluated: List[Dict[str, Any]] = []
    for r in rows:
        sym = str(r["symbol"]).upper()
        if sym in seen_syms:
            continue
        seen_syms.add(sym)
        start_px = float(r["start_price"])
        cur_px = float(r["current_price"])
        base = float(r["base_target"])
        bear = float(r["bear_target"]) if r["bear_target"] is not None else base * 0.8
        bull = float(r["bull_target"]) if r["bull_target"] is not None else base * 1.2
        implied = (base - start_px) / start_px
        realized = (cur_px - start_px) / start_px
        in_band = bear <= cur_px <= bull
        if implied >= 0:
            hit_base = cur_px >= base * 0.95 or realized >= implied * 0.75
        else:
            hit_base = cur_px <= base * 1.05
        evaluated.append({
            "regime": str(r["weighting_regime"] or "Balanced"),
            "implied": implied,
            "realized": realized,
            "in_band": in_band,
            "hit_base": hit_base,
        })

    n = len(evaluated)
    if n == 0:
        return empty

    regime_buckets: Dict[str, List[Dict[str, Any]]] = {}
    for item in evaluated:
        regime_buckets.setdefault(item["regime"], []).append(item)

    by_regime = []
    for reg, items in sorted(regime_buckets.items()):
        rn = len(items)
        by_regime.append({
            "regime": reg,
            "count": rn,
            "within_band_pct": round(sum(1 for x in items if x["in_band"]) / rn, 4),
            "hit_base_pct": round(sum(1 for x in items if x["hit_base"]) / rn, 4),
            "avg_implied_upside_pct": round(sum(x["implied"] for x in items) / rn, 4),
            "avg_realized_return_pct": round(sum(x["realized"] for x in items) / rn, 4),
        })

    return {
        "min_age_days": max(1, int(min_age_days)),
        "cutoff_date": cutoff,
        "evaluated_count": n,
        "within_band_pct": round(sum(1 for x in evaluated if x["in_band"]) / n, 4),
        "hit_base_pct": round(sum(1 for x in evaluated if x["hit_base"]) / n, 4),
        "avg_implied_upside_pct": round(sum(x["implied"] for x in evaluated) / n, 4),
        "avg_realized_return_pct": round(sum(x["realized"] for x in evaluated) / n, 4),
        "by_regime": by_regime,
    }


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


def get_1w_price_trajectories(
    conn: sqlite3.Connection,
    symbols: List[str],
    live_prices: Dict[str, Optional[float]],
) -> Dict[str, Tuple[List[float], Optional[float]]]:
    """Return up to 6-point (~5 trading days -> today) sparkline + decimal 1W % change per symbol."""
    clean_syms = sorted({str(s).upper() for s in symbols if s})
    if not clean_syms:
        return {}

    def _safe_float(val: Any) -> Optional[float]:
        if val is None:
            return None
        try:
            return float(val)
        except (TypeError, ValueError):
            return None

    history_by_sym: Dict[str, List[Tuple[str, float]]] = {}
    try:
        placeholders = ",".join("?" for _ in clean_syms)
        rows = conn.execute(
            f"""
            SELECT symbol, date, price
            FROM score_history
            WHERE symbol IN ({placeholders})
              AND price IS NOT NULL
              AND price > 0
            ORDER BY symbol ASC, date DESC
            """,
            clean_syms,
        ).fetchall()
        for r in rows:
            sym = str(r["symbol"]).upper()
            bucket = history_by_sym.setdefault(sym, [])
            if len(bucket) >= 12:
                continue
            px = _safe_float(r["price"])
            if px is None or px <= 0:
                continue
            bucket.append((str(r["date"] or "")[:10], px))
    except Exception:
        return {}

    today_str = datetime.now(timezone.utc).date().isoformat()
    out: Dict[str, Tuple[List[float], Optional[float]]] = {}
    for sym in clean_syms:
        chron = list(reversed(history_by_sym.get(sym, [])))
        dedup: List[Tuple[str, float]] = []
        for dt_s, px in chron:
            if dedup and abs(px - dedup[-1][1]) < 1e-9:
                # Keep the later date for identical holiday/weekend closes.
                dedup[-1] = (dt_s, px)
            else:
                dedup.append((dt_s, px))

        live_px = _safe_float(live_prices.get(sym))
        if live_px is not None and live_px > 0:
            if dedup and dedup[-1][0] == today_str:
                dedup[-1] = (today_str, live_px)
            elif (
                not dedup
                or abs(live_px - dedup[-1][1]) >= 1e-9
                or len(dedup) < 2
            ):
                dedup.append((today_str, live_px))

        pts = [round(px, 4) for _, px in dedup[-6:]]
        chg_1w: Optional[float] = None
        if len(pts) >= 2 and pts[0] > 0:
            chg_1w = round((pts[-1] - pts[0]) / pts[0], 6)
        out[sym] = (pts, chg_1w)
    return out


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


def get_cached_company_profile(
    conn: sqlite3.Connection,
    symbol: str,
    max_age_days: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """Return the persisted CompanyProfile dict for a symbol, or None if missing/expired."""
    sym = (symbol or "").strip().upper()
    if not sym:
        return None
    try:
        row = conn.execute(
            "SELECT profile_json, updated_at FROM stock_company_profiles WHERE symbol = ?",
            (sym,),
        ).fetchone()
    except sqlite3.OperationalError:
        return None
    if not row:
        return None

    if max_age_days is not None:
        raw_ts = str(row["updated_at"] or "").strip()
        if not raw_ts:
            return None
        try:
            ts = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            if (datetime.now(timezone.utc) - ts).total_seconds() > max_age_days * 86400:
                return None
        except Exception:
            return None

    try:
        parsed = json.loads(row["profile_json"])
    except Exception:
        return None
    if not isinstance(parsed, dict) or not any(v is not None and v != "" and v != [] for v in parsed.values()):
        return None
    return parsed


def upsert_company_profile(
    conn: sqlite3.Connection,
    symbol: str,
    profile: Optional[Any],
    commit: bool = True,
) -> None:
    """Persist a non-empty CompanyProfile dict/model to SQLite."""
    sym = (symbol or "").strip().upper()
    if not sym or profile is None:
        return
    if hasattr(profile, "model_dump"):
        payload = profile.model_dump()
    elif isinstance(profile, dict):
        payload = dict(profile)
    else:
        return

    if not any(v is not None and v != "" and v != [] for v in payload.values()):
        return

    now_iso = datetime.now(timezone.utc).isoformat()
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO stock_company_profiles (symbol, profile_json, updated_at)
            VALUES (?, ?, ?)
            """,
            (sym, json.dumps(payload), now_iso),
        )
        if commit:
            conn.commit()
    except sqlite3.OperationalError:
        pass
