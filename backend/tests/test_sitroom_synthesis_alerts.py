"""Tests for non-kinetic severity, US state extraction, local wire auto-synthesis,
Alert Level Algorithm v2, Homeland/Local Watch integration, and Metis nudges.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json

import pytest

from app.apps.sitroom import ai_brief, domestic_intel, intel, theaters
from app.core import metis_proactive
from app.core.database import get_connection, init_db


@pytest.fixture
def sitroom_db(tmp_path, monkeypatch):
    monkeypatch.setenv("CREDENZA_TESTING", "1")
    db_file = tmp_path / "sitroom_synth_test.db"
    monkeypatch.setenv("CREDENZA_DB_PATH", str(db_file))
    init_db()
    conn = get_connection()
    yield conn
    conn.close()


def test_non_kinetic_severity_and_infra_detection():
    score, level = theaters.score_severity(
        "US power grid emergency declared in five states to prevent winter blackouts"
    )
    assert level in ("high", "critical")
    assert score >= 60
    assert theaters.is_infra_emergency_text(
        "US power grid emergency declared in five states to prevent winter blackouts"
    )
    assert theaters.is_infra_emergency_text("DOE 202(c) order issued for Midwest grid")
    assert not theaters.is_infra_emergency_text("Diplomatic summit concludes in Geneva")


def test_extract_us_states_avoids_lowercase_prose_false_positives():
    assert theaters.extract_us_states(
        "A power grid emergency is active in five US states, including Indiana and Colorado."
    ) == ["CO", "IN"]
    assert theaters.extract_us_states("Local watch active in Fishers, IN and Austin, TX.") == ["IN", "TX"]
    # Lowercase prepositions ("in", "or", "me", "hi", "ok") must NEVER match
    assert theaters.extract_us_states("declared in five states or more to help me stay ok") == []


def test_local_wire_auto_synthesis_guarantees_us_domestic_and_caches(sitroom_db, monkeypatch):
    now = datetime.now(timezone.utc).isoformat()
    sample_articles = [
        {
            "id": "rss_us_grid_1",
            "title": "US power grid emergency declared in five states including Indiana",
            "summary": "Federal regulators warned of winter blackout risks in Indiana and Colorado.",
            "publisher": "Wire A",
            "theater": "us_domestic",
            "category": "energy_infra",
            "severity": "high",
            "severity_score": 64,
            "published_at": now,
            "link": "https://example.com/grid-1",
            "location_name": "Indiana, USA",
        },
        {
            "id": "rss_us_grid_2",
            "title": "Power grid emergency hits five states as winter blackout concerns grow",
            "summary": "Midwest utilities cited Indiana generation pressure.",
            "publisher": "Wire B",
            "theater": "us_domestic",
            "category": "energy_infra",
            "severity": "high",
            "severity_score": 64,
            "published_at": now,
            "link": "https://example.com/grid-2",
            "location_name": "Indiana, USA",
        },
        {
            "id": "rss_iran_1",
            "title": "Missile strike reported near Strait of Hormuz",
            "summary": "Naval forces responded after barrage.",
            "publisher": "Wire C",
            "theater": "iran_me",
            "category": "airstrike_missile",
            "severity": "critical",
            "severity_score": 82,
            "published_at": now,
            "link": "https://example.com/iran-1",
            "location_name": "Strait of Hormuz",
        },
        {
            "id": "rss_iran_2",
            "title": "Strait of Hormuz missile strike triggers tanker alert",
            "summary": "Multiple outlets confirm missile intercept.",
            "publisher": "Wire D",
            "theater": "iran_me",
            "category": "airstrike_missile",
            "severity": "critical",
            "severity_score": 82,
            "published_at": now,
            "link": "https://example.com/iran-2",
            "location_name": "Strait of Hormuz",
        },
    ]

    llm_calls = []
    gemini_called = []

    monkeypatch.setattr(
        ai_brief,
        "fetch_osint_news",
        lambda conn, theater="all", category="all", q="", force=False: (sample_articles, [], False),
    )
    monkeypatch.setattr(ai_brief, "is_interactive_local_llm_busy", lambda: False)

    def fake_local_json(conn, prompt, **kwargs):
        llm_calls.append(prompt)
        if "us_domestic" in prompt:
            return (
                {
                    "headline": "Five-State Power Grid Emergency Hits Indiana and Colorado",
                    "severity": "high",
                    "affected_states": ["IN", "CO"],
                    "infra_emergency": True,
                    "what_happened": "Two outlets report a winter power grid emergency affecting Indiana and Colorado.",
                    "confirmed_points": ["Indiana and Colorado are under emergency grid orders."],
                    "disputed_or_unclear": ["Total duration of emergency orders remains unclear."],
                    "market_angle": "Natural gas and power utilities may see heightened volatility.",
                },
                "local:test-model",
            )
        return (
            {
                "headline": "Missile Strike Near Strait of Hormuz Triggers Tanker Alert",
                "severity": "critical",
                "affected_states": [],
                "infra_emergency": False,
                "what_happened": "Two outlets report a missile strike near the Strait of Hormuz.",
                "confirmed_points": ["Tanker advisories issued."],
                "disputed_or_unclear": ["Attribution remains unconfirmed."],
                "market_angle": "Crude oil premiums rising.",
            },
            "local:test-model",
        )

    monkeypatch.setattr(ai_brief, "call_local_loaded_json", fake_local_json)
    monkeypatch.setattr(ai_brief, "call_gemini_json", lambda *a, **k: gemini_called.append(1))

    res = ai_brief.run_local_wire_cluster_syntheses(sitroom_db, max_clusters=4, force=False)
    assert res["synthesized_count"] == 2
    assert len(gemini_called) == 0

    # Verify us_domestic brief persisted with states and infra flag
    us_briefs = ai_brief.get_cached_wire_syntheses(sitroom_db, theater="us_domestic")
    assert len(us_briefs) == 1
    assert us_briefs[0]["affected_states"] == ["CO", "IN"]
    assert us_briefs[0]["infra_emergency"] is True
    assert us_briefs[0]["auto_synthesized"] is True

    # Repeat call should hit cache and skip redundant local GPU work
    res2 = ai_brief.run_local_wire_cluster_syntheses(sitroom_db, max_clusters=4, force=False)
    assert res2["synthesized_count"] == 0
    assert len(llm_calls) == 2


def test_alert_algo_v2_partial_utc_day_and_infra_floor():
    now = datetime.now(timezone.utc)
    cutoff_24h = now - timedelta(hours=24)
    th = {
        "id": "iran_me",
        "name": "Iran & Middle East",
        "short_name": "Iran/ME",
        "description": "Test",
        "center_lat": 30.0,
        "center_lng": 50.0,
        "zoom": 5,
        "market_channels": ["CL=F"],
    }
    # Simulate partial UTC day (100 today vs 2400 yesterday vs 1500 prior days)
    tl = [
        {"date": (now - timedelta(days=3)).strftime("%Y-%m-%d"), "volume": 1500, "avg_tone": -3.2},
        {"date": (now - timedelta(days=2)).strftime("%Y-%m-%d"), "volume": 1600, "avg_tone": -3.5},
        {"date": (now - timedelta(days=1)).strftime("%Y-%m-%d"), "volume": 2400, "avg_tone": -4.6},
        {"date": now.strftime("%Y-%m-%d"), "volume": 100, "avg_tone": -5.0},
    ]
    articles = [
        {"severity": "critical", "published_at": now.isoformat()},
        {"severity": "high", "published_at": now.isoformat()},
    ]
    ctx = {
        "triage_clusters": {"iran_me": [{"severity": "critical", "escalation_score": 82, "source_count": 10}]},
        "wire_syntheses": {},
        "polymarket": {"iran_me": [{"yes_prob": 72.0, "change_24h_pts": 12.0}]},
        "convergence_anomalies": {"iran_me": 2},
        "local_state_code": "IN",
    }
    summary = intel._build_theater_summary(th, articles, tl, cutoff_24h, signal_ctx=ctx)
    assert summary["surge_pct_24h"] > 0  # NOT -92%!
    assert summary["escalation_score"] >= 78
    assert summary["alert_level"] == "CRITICAL"
    assert len(summary["score_breakdown"]) >= 5

    # Corroborated US infrastructure emergency matching Local Watch state lifts floor to >= 52 (ELEVATED)
    score, level, _, breakdown = intel.compute_theater_alert_v2(
        theater_id="us_domestic",
        events_24h=4,
        prior_daily_avg=4.0,
        high_cnt=2,
        total_articles=6,
        avg_tone=None,
        wire_syntheses=[
            {
                "severity": "high",
                "source_count": 3,
                "infra_emergency": True,
                "affected_states": ["IN", "CO"],
                "category": "energy_infra",
            }
        ],
        local_state_code="IN",
    )
    assert score >= 52
    assert level in ("ELEVATED", "HIGH")
    assert any(c["label"] == "Acute Floor" for c in breakdown)


def test_homeland_local_watch_and_metis_nudge_for_indiana_grid(sitroom_db):
    now = datetime.now(timezone.utc)
    # Configure Local Safety Watch for Fishers, IN (real table: sitroom_provider_config)
    sitroom_db.execute(
        """
        INSERT INTO sitroom_provider_config (provider, config_json, updated_at)
        VALUES ('local_safety_watch', ?, ?)
        ON CONFLICT(provider) DO UPDATE SET config_json = excluded.config_json, updated_at = excluded.updated_at
        """,
        (json.dumps({"state_code": "IN", "locations": ["Fishers, IN"], "authority_links": []}), now.isoformat()),
    )
    # Seed legacy-style cluster brief missing theater/affected_states/infra_emergency to verify backfill!
    sitroom_db.execute(
        """
        INSERT INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at)
        VALUES ('cluster_brief:rss_indiana_grid', ?, ?)
        """,
        (
            json.dumps(
                {
                    "cluster_key": "rss_indiana_grid",
                    "headline": "US Power Grid Emergency Hits Five States",
                    "corroboration_grade": "MODERATE",
                    "source_count": 3,
                    "what_happened": "A power grid emergency is active in five US states, including Indiana and Colorado.",
                    "confirmed_points": ["Power grid emergency active in Indiana and Colorado."],
                    "disputed_or_unclear": [],
                    "market_angle": "",
                    "model_used": "local:gemma4:26b",
                    "generated_at": now.isoformat(),
                }
            ),
            now.isoformat(),
        ),
    )
    # Seed quiet domestic snapshots
    sitroom_db.execute(
        """
        INSERT INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at)
        VALUES ('domestic_ground_truth_v1', ?, ?),
               ('domestic_directives_v1', '[]', ?),
               ('domestic_chatter_v2', ?, ?),
               ('domestic_local_watch_v1', ?, ?)
        """,
        (
            json.dumps(
                {
                    "ground_truth_index": 19,
                    "events_7d": 10,
                    "events_30d": 40,
                    "baseline_weekly_avg_90d": 15.0,
                    "vs_baseline_pct": -33.3,
                    "peaceful_count": 10,
                    "intervention_count": 0,
                    "violent_count": 0,
                    "peaceful_pct": 100.0,
                    "fema_summary": {"count_30d": 1, "monthly_avg_90d": 2.0, "recent": []},
                    "ntas_status": {"status": "quiet", "level": "No Active Alert", "alerts": []},
                    "cisa_ics_summary": {"count_14d": 0, "grid_energy_14d": 0, "recent": []},
                    "daily_series": [],
                    "events": [],
                    "updated_at": now.isoformat(),
                }
            ),
            now.isoformat(),
            now.isoformat(),
            json.dumps(
                {
                    "chatter_index": 22,
                    "verdict": "quiet",
                    "verdict_label": "Quiet",
                    "verdict_summary": "Quiet",
                    "top_chatter_topics": [],
                    "posts": [],
                    "polymarket_markets": [],
                    "sources_status": {},
                    "updated_at": now.isoformat(),
                }
            ),
            now.isoformat(),
            json.dumps(
                {
                    "config": {"state_code": "IN", "locations": ["Fishers, IN"], "authority_links": []},
                    "nws_alerts": [],
                    "breaking_items": [],
                    "authority_links": [],
                    "active_critical_count": 0,
                    "sources_status": {"nws_cap": "ok", "local_wire": "ok"},
                    "updated_at": now.isoformat(),
                    "_sig": json.dumps(
                        {"authority_links": [], "locations": ["Fishers, IN"], "state_code": "IN"},
                        sort_keys=True,
                    ),
                }
            ),
            now.isoformat(),
        ),
    )
    sitroom_db.commit()

    # 1. Homeland Ground Truth lifts & highlights Indiana state match
    ov = domestic_intel.get_domestic_intel_overview(sitroom_db, window="90d", force=False)
    gt = ov["ground_truth"]
    assert gt["ground_truth_index"] >= 52
    assert gt["alert_level"] == "ELEVATED"
    assert gt["infra_emergency_count"] >= 1
    assert gt["wire_syntheses"][0]["local_state_match"] is True
    assert "IN" in gt["wire_syntheses"][0]["affected_states"]
    assert any(d["threat_vector"] == "grid_energy" for d in ov["directives"])

    # 2. Local Safety Watch merges the Indiana grid alert
    lw = domestic_intel.fetch_local_safety_watch(sitroom_db, force=False)
    assert len(lw["breaking_items"]) >= 1
    assert lw["breaking_items"][0]["category"] == "infrastructure"
    assert "IN" in lw["breaking_items"][0]["matched_location"]

    # 3. Metis proactive pulse emits sitroom_homeland nudge once (24h dedup)
    res_1 = metis_proactive.run_metis_proactive_pulse(sitroom_db, now_utc=now)
    homeland_nudges = [n for n in (res_1.get("nudges") or []) if n.get("category") == "sitroom_homeland"]
    assert len(homeland_nudges) == 1
    assert "(IN)" in homeland_nudges[0]["title"]
    assert homeland_nudges[0]["action_hash"] == "#/sitroom/domestic"

    res_2 = metis_proactive.run_metis_proactive_pulse(sitroom_db, now_utc=now + timedelta(minutes=15))
    assert not any(n.get("category") == "sitroom_homeland" for n in (res_2.get("nudges") or []))


def test_local_watch_fishers_in_rejects_india_fisherfolk_and_stale_items(monkeypatch):
    from email.utils import format_datetime
    from unittest.mock import MagicMock

    now = datetime.now(timezone.utc)
    recent_pub = format_datetime(now - timedelta(hours=2))
    stale_pub = format_datetime(now - timedelta(days=300))
    ancient_pub = format_datetime(now - timedelta(days=2000))
    captured_urls = []

    rss_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Google News</title>
      <item>
        <title>Climate Change, COVID-19 Burden India's Fisherfolk: Sustaining Livelihood in Lockdown - TERI</title>
        <link>https://example.org/india-old</link>
        <pubDate>{ancient_pub}</pubDate>
        <description>India's fishing community faced lockdown hardships.</description>
      </item>
      <item>
        <title>India's Fisherfolk hit by lockdown emergency today</title>
        <link>https://example.org/india-fresh</link>
        <pubDate>{recent_pub}</pubDate>
        <description>Fishing harbour crews in India face lockdown restrictions.</description>
      </item>
      <item>
        <title>Noblesville man accused of 2023 Fishers shooting arrested</title>
        <link>https://example.org/fishers-stale</link>
        <pubDate>{stale_pub}</pubDate>
        <description>Arrest following 2023 shooting in Fishers, Indiana.</description>
      </item>
      <item>
        <title>Fishers, Indiana power grid emergency alert issued for Hamilton County</title>
        <link>https://example.org/fishers-real</link>
        <pubDate>{recent_pub}</pubDate>
        <description>Residents in Fishers, IN advised to conserve power amid grid emergency.</description>
      </item>
    </channel></rss>"""

    def fake_get(url, *a, **kw):
        captured_urls.append(str(url))
        resp = MagicMock()
        resp.status_code = 200
        resp.text = rss_xml
        return resp

    monkeypatch.setattr(domestic_intel.requests, "get", fake_get)
    items, deg = domestic_intel._fetch_local_location_rss("Fishers, IN", now, fallback_state="IN")
    assert deg is False
    assert len(captured_urls) == 1
    assert "Fishers" in captured_urls[0] and "Indiana" in captured_urls[0]
    assert len(items) == 1
    assert "Hamilton County" in items[0]["title"]
    assert items[0]["category"] == "infrastructure"


def test_sitroom_wire_synthesis_standalone_scheduler_job(sitroom_db, monkeypatch):
    from app.core import scheduler
    from app.core.database import save_core_settings

    save_core_settings(sitroom_db, {"local_llm_enabled": True})
    called = {}

    def fake_synth(conn, *, max_clusters=8, force=False):
        called["max_clusters"] = max_clusters
        called["force"] = force
        return {"synthesized_count": 3, "skipped_reason": "", "cluster_keys": ["a", "b", "c"], "errors": []}

    monkeypatch.setattr(ai_brief, "run_local_wire_cluster_syntheses", fake_synth)
    res = scheduler.execute_job_sync("sitroom_wire_synthesis", manual=True, conn_override=sitroom_db)
    assert called == {"max_clusters": 8, "force": False}
    assert res["status"] == "ok"
    assert "Synthesized 3 Intel Wire cluster(s) locally" in res["telemetry"]["last_summary"]
