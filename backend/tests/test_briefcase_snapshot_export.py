"""Tests for the sanitized public Briefcase OSINT snapshot exporter."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from export_briefcase_snapshot import _audit_serialized_json, export_briefcase_snapshot


FAKE_GEMINI_KEY = "AIza" + "SyBaitSecretKey1234567890ABCDEFGHIJ"


def _build_temp_briefcase_db(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.execute(
        "CREATE TABLE sitroom_snapshot_cache (cache_key TEXT PRIMARY KEY, payload_json TEXT, updated_at TEXT)"
    )
    cur.execute("CREATE TABLE core_settings (key TEXT PRIMARY KEY, value TEXT)")
    cur.execute(
        "CREATE TABLE sitroom_watch_rules (id INTEGER PRIMARY KEY, keyword TEXT, theater TEXT)"
    )
    cur.execute(
        "CREATE TABLE sitroom_cases (id INTEGER PRIMARY KEY, title TEXT, notes TEXT)"
    )

    # Bait private data that MUST NEVER appear in exported snapshot
    cur.execute(
        "INSERT INTO core_settings VALUES (?, ?)",
        ("gemini_api_key", FAKE_GEMINI_KEY),
    )
    cur.execute(
        "INSERT INTO sitroom_watch_rules VALUES (?, ?, ?)",
        (1, "PRIVATE_WATCH_KEYWORD_999", "iran_me"),
    )
    cur.execute(
        "INSERT INTO sitroom_cases VALUES (?, ?, ?)",
        (1, "Private Dossier Title", "SUPER_SECRET_DOSSIER_NOTE_XYZ"),
    )
    cur.execute(
        "INSERT INTO sitroom_snapshot_cache VALUES (?, ?, ?)",
        (
            "domestic_local_watch_v1",
            json.dumps(
                {
                    "locations": ["123 Private Maple Street"],
                    "email": "personal.user@example.org",
                }
            ),
            "2026-12-27T04:00:00+00:00",
        ),
    )

    # Public OSINT cache entries (including dirty RSS text that must be redacted)
    cur.execute(
        "INSERT INTO sitroom_snapshot_cache VALUES (?, ?, ?)",
        (
            "rss_articles",
            json.dumps(
                {
                    "sig": [],
                    "articles": [
                        {
                            "id": "rss_1",
                            "title": "Bab el-Mandeb Naval Escort Update",
                            "link": "https://feeds.example.com/maritime/1",
                            "summary": "<p>Press desk tip@newsroom.example.com reported from 192.168.50.23 and /home/david/secret.</p>",
                            "published_at": "2026-12-27T04:00:00+00:00",
                            "publisher": "Maritime Wire",
                            "theater": "iran_me",
                            "category": "maritime",
                            "severity": "high",
                            "severity_score": 76,
                            "location_name": "Red Sea",
                            "lat": 13.5,
                            "lng": 43.2,
                        },
                        {
                            "id": "rss_bad_url",
                            "title": "Bad Scheme Test",
                            "link": "javascript:alert(1)",
                            "summary": "Safe summary text.",
                            "published_at": "2026-12-27T03:00:00+00:00",
                            "publisher": "Wire",
                            "theater": "ukraine",
                            "category": "security",
                            "severity": "moderate",
                            "severity_score": 40,
                        },
                    ],
                }
            ),
            "2026-12-27T04:10:00+00:00",
        ),
    )
    cur.execute(
        "INSERT INTO sitroom_snapshot_cache VALUES (?, ?, ?)",
        (
            "telemetry:hazards",
            json.dumps(
                {
                    "hazards": [
                        {
                            "id": "eq_1",
                            "kind": "earthquake",
                            "title": "M5.2 Offshore Example",
                            "category": "Earthquake",
                            "severity": "high",
                            "magnitude": 5.2,
                            "depth_km": 40.0,
                            "lat": 10.0,
                            "lon": 125.0,
                            "tsunami": False,
                            "fab_zone_risk": False,
                            "theater": "indo_pacific",
                            "occurred_at": "2026-12-27T03:30:00+00:00",
                            "url": "https://earthquake.usgs.gov/example",
                        }
                    ],
                    "space_weather": {
                        "kp_index": 2.33,
                        "kp_max_24h": 3.0,
                        "kp_time": "2026-12-27T00:00:00",
                        "storm_scale": "G0",
                        "storm_label": "Quiet",
                        "alerts": [],
                    },
                }
            ),
            "2026-12-27T04:10:00+00:00",
        ),
    )
    cur.execute(
        "INSERT INTO sitroom_snapshot_cache VALUES (?, ?, ?)",
        (
            "market_proxies",
            json.dumps(
                [
                    {
                        "symbol": "CL=F",
                        "name": "WTI Crude Oil",
                        "group": "Energy",
                        "theaters": ["iran_me"],
                        "price": 80.5,
                        "change_pct": -0.004,
                    }
                ]
            ),
            "2026-12-27T04:10:00+00:00",
        ),
    )
    cur.execute(
        "INSERT INTO sitroom_snapshot_cache VALUES (?, ?, ?)",
        (
            "polymarket_markets",
            json.dumps(
                [
                    {
                        "id": "pm_1",
                        "event_id": "ev_1",
                        "slug": "oil-move",
                        "title": "Crude above $90?",
                        "question": "Will WTI close above $90?",
                        "outcome_label": "Q1",
                        "theater": "iran_me",
                        "yes_prob": 22.5,
                        "change_24h_pts": 3.1,
                        "volume_24h": 50000,
                        "total_volume": 200000,
                        "liquidity": 45000,
                        "url": "https://polymarket.com/event/oil-move",
                        "source": "Polymarket",
                    }
                ]
            ),
            "2026-12-27T04:10:00+00:00",
        ),
    )
    cur.execute(
        "INSERT INTO sitroom_snapshot_cache VALUES (?, ?, ?)",
        (
            "crosscheck_external_v1",
            json.dumps(
                {
                    "state_dept": [{"country": "Test", "level": 4}],
                    "gdacs": [{"title": "Alert"}],
                    "reliefweb": [{"title": "Report"}],
                    "cisa_kev": {
                        "recent_14d_count": 5,
                        "ransomware_14d_count": 1,
                        "total_count": 1500,
                        "recent_items": [
                            {
                                "cve_id": "CVE-2026-0001",
                                "vendor": "VendorA",
                                "product": "ProdA",
                                "date_added": "2026-12-20",
                            }
                        ],
                    },
                }
            ),
            "2026-12-27T04:10:00+00:00",
        ),
    )
    conn.commit()
    conn.close()


def test_export_briefcase_snapshot_strips_private_data_and_keeps_public(tmp_path: Path) -> None:
    db_path = tmp_path / "briefcase.db"
    _build_temp_briefcase_db(db_path)

    snap = export_briefcase_snapshot(db_path)
    raw = json.dumps(snap)

    assert snap["schema_version"] == 1
    assert len(snap["articles"]) == 2
    assert len(snap["hazards"]) == 1
    assert snap["space_weather"]["storm_scale"] == "G0"
    assert snap["market_proxies"][0]["symbol"] == "CL=F"
    assert snap["prediction_markets"][0]["yes_prob"] == 22.5
    assert snap["crosscheck_summary"]["state_dept_level4_count"] == 1
    assert snap["crosscheck_summary"]["cisa_kev"]["recent_14d_count"] == 5
    assert any(t["id"] == "iran_me" for t in snap["theaters"])
    assert snap["articles"][1]["link"] == ""  # javascript: stripped

    # Zero bait leaks
    for forbidden in (
        FAKE_GEMINI_KEY,
        "PRIVATE_WATCH_KEYWORD_999",
        "SUPER_SECRET_DOSSIER_NOTE_XYZ",
        "Private Dossier Title",
        "123 Private Maple Street",
        "personal.user@example.org",
        "tip@newsroom.example.com",
        "192.168.50.23",
        "/home/david/secret",
    ):
        assert forbidden not in raw

    # Final audit passes cleanly
    _audit_serialized_json(raw)
