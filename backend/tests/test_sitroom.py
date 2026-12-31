from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import json
from pathlib import Path
import sys
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
import pandas as pd
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.core import database


def _require_stocks_table(conn) -> None:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='stocks'"
    ).fetchone()
    if row is None:
        pytest.skip("Full-suite stocks table not present in Standalone Briefcase")


@pytest.fixture
def sitroom_client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_sitroom.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db(db_file)

    from app.apps.sitroom import intel, polymarket, telemetry, youtube_feed

    empty_pm = MagicMock()
    empty_pm.status_code = 200
    empty_pm.json.return_value = []
    monkeypatch.setattr(polymarket.requests, "get", lambda *a, **kw: empty_pm)

    empty_tel = MagicMock()
    empty_tel.status_code = 200
    empty_tel.headers = {}
    empty_tel.json.return_value = {}
    monkeypatch.setattr(telemetry.requests, "get", lambda *a, **kw: empty_tel)

    intel.invalidate_sitroom_intel_caches()
    youtube_feed.invalidate_sitroom_youtube_cache()
    telemetry.invalidate_telemetry_caches()
    return db_file, TestClient(main.app)


def _mock_gdelt_geo_response():
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [56.25, 26.56]},
                "properties": {
                    "name": "Strait of Hormuz, Iran",
                    "count": 14,
                    "html": '<a href="https://example.com/hormuz-tanker">Iran naval patrol near Strait of Hormuz</a>',
                },
            },
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [30.52, 50.45]},
                "properties": {
                    "name": "Kyiv, Ukraine",
                    "count": 9,
                    "html": '<a href="https://example.com/kyiv-strike">Overnight missile barrage intercepted over Kyiv</a>',
                },
            },
        ],
    }


def _mock_rss_xml(title: str, link: str, pub_date: str | None = None) -> str:
    effective_pub = pub_date or format_datetime(datetime.now(timezone.utc) - timedelta(hours=2), usegmt=True)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <title>OSINT Wire</title>
        <item>
          <title>{title}</title>
          <link>{link}</link>
          <description>Conflict update regarding {title}</description>
          <pubDate>{effective_pub}</pubDate>
        </item>
      </channel>
    </rss>"""


def test_sitroom_schema_seeds_defaults(sitroom_client):
    _, client = sitroom_client

    r_feeds = client.get("/api/sitroom/rss-feeds")
    assert r_feeds.status_code == 200
    feeds = r_feeds.json()
    assert len(feeds) == 36
    assert any("Google News: Breaking Strikes (1h)" == f["name"] for f in feeds)
    assert any("Google News: Americas & Caribbean" == f["name"] for f in feeds)
    assert any("Reuters World (RSSHub)" == f["name"] for f in feeds)
    assert any("38 North" == f["name"] for f in feeds)
    assert any("Ukrainska Pravda" == f["name"] for f in feeds)
    assert any("Times of Israel" == f["name"] for f in feeds)
    assert any("BBC Latin America" == f["name"] for f in feeds)
    assert any("BBC US & Canada" == f["name"] for f in feeds)
    assert any("CISA Cybersecurity Advisories" == f["name"] for f in feeds)
    assert any("gCaptain Maritime" == f["name"] for f in feeds)
    assert any("International Crisis Group" == f["name"] for f in feeds)
    assert any("Bellingcat" == f["name"] for f in feeds)
    assert any("Foreign Policy" == f["name"] for f in feeds)

    r_ch = client.get("/api/sitroom/youtube/channels")
    assert r_ch.status_code == 200
    channels = r_ch.json()
    assert len(channels) == 14
    assert any(c["name"] == "Perun" for c in channels)
    assert any(c["name"] == "What's Going on With Shipping?" for c in channels)
    assert any(c["name"] == "Sub Brief" for c in channels)


def test_sitroom_map_and_geocoding(sitroom_client, monkeypatch):
    from app.apps.sitroom import intel

    def fake_get(url, params=None, headers=None, timeout=10):
        resp = MagicMock()
        resp.status_code = 200
        if "api.gdeltproject.org/api/v2/geo/geo" in url:
            resp.json.return_value = _mock_gdelt_geo_response()
            return resp
        if "api.gdeltproject.org/api/v2/doc/doc" in url:
            mode = (params or {}).get("mode", "")
            if mode == "timelinevolraw":
                resp.json.return_value = {
                    "timeline": [
                        {
                            "data": [
                                {"date": "20261205T000000Z", "value": 10},
                                {"date": "20261206T000000Z", "value": 12},
                                {"date": "20261207T000000Z", "value": 28},
                            ]
                        }
                    ]
                }
            else:
                resp.json.return_value = {
                    "timeline": [
                        {
                            "data": [
                                {"date": "20261205T000000Z", "value": -3.1},
                                {"date": "20261207T000000Z", "value": -5.4},
                            ]
                        }
                    ]
                }
            return resp
        if "38north.org" in url:
            resp.text = _mock_rss_xml(
                "Pyongyang conducts ICBM missile launch drill near DMZ",
                "https://www.38north.org/report-1",
            )
            return resp
        resp.text = _mock_rss_xml(
            "Drone attack reported near Isfahan and Natanz in Iran",
            "https://example.com/iran-news",
        )
        return resp

    monkeypatch.setattr(intel.requests, "get", fake_get)
    monkeypatch.setattr(intel.yf, "download", lambda *a, **kw: pd.DataFrame())
    db_file, client = sitroom_client

    conn = database.get_connection(db_file)
    try:
        intel.warm_sitroom_caches(conn, gdelt_pace_seconds=0.0)
    finally:
        conn.close()

    r_map = client.get("/api/sitroom/map?theater=global&window=72h")
    assert r_map.status_code == 200, r_map.text
    body = r_map.json()
    assert body["gdelt_count"] >= 2
    assert body["osint_count"] >= 1
    assert len(body["sites"]) >= 15
    assert any(e["theater"] == "korea" for e in body["events"])
    assert any(e["theater"] == "iran_me" for e in body["events"])


def test_sitroom_theater_detail_and_cached_sitrep(sitroom_client, monkeypatch):
    from app.apps.sitroom import ai_brief, intel

    gdelt_calls = {"count": 0}

    def fake_get(url, params=None, headers=None, timeout=10):
        resp = MagicMock()
        resp.status_code = 200
        if "geo/geo" in url:
            gdelt_calls["count"] += 1
            resp.json.return_value = _mock_gdelt_geo_response()
        elif "doc/doc" in url:
            gdelt_calls["count"] += 1
            resp.json.return_value = {
                "timeline": [{"data": [{"date": "20261206T000000Z", "value": 15}, {"date": "20261207T000000Z", "value": 30}]}]
            }
        else:
            resp.text = _mock_rss_xml(
                "Tehran warns on Hormuz shipping after airstrike report",
                "https://example.com/tehran-1",
            )
        return resp

    monkeypatch.setattr(intel.requests, "get", fake_get)
    monkeypatch.setattr(intel.yf, "download", lambda *a, **kw: pd.DataFrame())

    db_file, client = sitroom_client
    database.save_core_settings(database.get_connection(db_file), {"gemini_api_key": "fake-key"})

    calls = {"count": 0}

    def fake_gemini(api_key, prompt, temperature=0.2, timeout=45):
        calls["count"] += 1
        return {
            "headline": "Iran & Gulf Escalation Elevated Near Hormuz",
            "threat_level": "HIGH",
            "escalation_trajectory": "Escalating",
            "executive_summary": "Naval patrols and strike posture around Hormuz remain elevated.",
            "key_developments": ["Patrol surge near Hormuz"],
            "watchouts_72h": ["Tanker transit delays"],
            "market_implications": ["Upside risk to Brent and WTI crude"],
            "confidence_note": "Synthesized from GDELT and OSINT dispatches.",
        }

    monkeypatch.setattr(ai_brief, "call_gemini_json", fake_gemini)

    r_det = client.get("/api/sitroom/theaters/iran_me")
    assert r_det.status_code == 200
    assert r_det.json()["summary"]["id"] == "iran_me"
    assert r_det.json()["timeline_source"] == "local_history"
    assert len(r_det.json()["timeline"]) >= 1
    assert gdelt_calls["count"] == 0

    r_sr1 = client.post("/api/sitroom/theaters/iran_me/sitrep")
    assert r_sr1.status_code == 200, r_sr1.text
    assert r_sr1.json()["cached"] is False
    assert r_sr1.json()["threat_level"] == "HIGH"
    assert calls["count"] == 1
    assert gdelt_calls["count"] == 0

    # Second call should serve from SQLite cache without invoking Gemini
    r_sr2 = client.post("/api/sitroom/theaters/iran_me/sitrep")
    assert r_sr2.status_code == 200
    assert r_sr2.json()["cached"] is True
    assert calls["count"] == 1
    assert gdelt_calls["count"] == 0


def test_sitroom_flashpoints_and_market_impact(sitroom_client, monkeypatch):
    from app.apps.sitroom import intel

    def fake_get(url, params=None, headers=None, timeout=10):
        resp = MagicMock()
        resp.status_code = 200
        if "geo/geo" in url:
            resp.json.return_value = _mock_gdelt_geo_response()
        elif "doc/doc" in url:
            from datetime import datetime, timedelta, timezone

            q = (params or {}).get("query", "")
            val_today = 45 if "Pyongyang" in q else 12
            _now = datetime.now(timezone.utc)
            resp.json.return_value = {
                "timeline": [
                    {
                        "data": [
                            {"date": (_now - timedelta(days=3)).strftime("%Y%m%dT000000Z"), "value": 8},
                            {"date": (_now - timedelta(days=2)).strftime("%Y%m%dT000000Z"), "value": 9},
                            {"date": (_now - timedelta(days=1)).strftime("%Y%m%dT000000Z"), "value": val_today},
                        ]
                    }
                ]
            }
        else:
            resp.text = _mock_rss_xml(
                "Pyongyang ballistic missile test triggers Korea alert",
                "https://example.com/korea-flash",
            )
        return resp

    monkeypatch.setattr(intel.requests, "get", fake_get)

    db_file, client = sitroom_client
    conn = database.get_connection(db_file)
    try:
        _require_stocks_table(conn)
        conn.execute(
            """
            INSERT INTO stocks (symbol, yahoo_symbol, name, price, change_pct, sector, industry, is_benchmark, in_watchlist)
            VALUES ('LMT', 'LMT', 'Lockheed Martin', 520.0, 0.021, 'Industrials', 'Aerospace & Defense', 0, 1),
                   ('XOM', 'XOM', 'Exxon Mobil', 118.0, 0.015, 'Energy', 'Oil & Gas Integrated', 0, 1)
            """
        )
        conn.execute(
            """
            INSERT INTO portfolio_holdings (symbol, shares, avg_cost, notes, updated_at)
            VALUES ('LMT', 10, 480.0, '', '2026-12-07T00:00:00Z'),
                   ('XOM', 20, 100.0, '', '2026-12-07T00:00:00Z')
            """
        )
        conn.commit()
        monkeypatch.setattr(intel.yf, "download", lambda *a, **kw: pd.DataFrame())
        intel.warm_sitroom_caches(conn, gdelt_pace_seconds=0.0)
    finally:
        conn.close()

    def no_network(*a, **kw):
        raise AssertionError("Cache-first flashpoints/market read should not perform HTTP calls")

    monkeypatch.setattr(intel.requests, "get", no_network)

    r_fp = client.get("/api/sitroom/flashpoints")
    assert r_fp.status_code == 200
    alerts = r_fp.json()["alerts"]
    assert len(alerts) == 7
    alert_theaters = {a["theater"] for a in alerts}
    assert {"americas_latam", "us_domestic"}.issubset(alert_theaters)
    korea = next(a for a in alerts if a["theater"] == "korea")
    assert korea["surge_pct_24h"] > 100.0

    r_mk = client.get("/api/sitroom/market-impact")
    assert r_mk.status_code == 200
    mk = r_mk.json()
    syms = {h["symbol"]: h for h in mk["portfolio_exposures"]}
    assert "LMT" in syms and "XOM" in syms
    assert mk["portfolio_total_exposed_value"] == pytest.approx(5200.0 + 2360.0)


def test_sitroom_rss_crud_ssrf_and_youtube(sitroom_client, monkeypatch):
    from app.apps.sitroom import ai_brief, youtube_feed

    _, client = sitroom_client
    db_file, _ = sitroom_client

    # SSRF block
    r_ssrf = client.post(
        "/api/sitroom/rss-feeds",
        json={"name": "Bad Local", "url": "http://127.0.0.1/rss.xml", "theater": "global", "category": "wire"},
    )
    assert r_ssrf.status_code == 400

    # Valid add/toggle/delete
    r_add = client.post(
        "/api/sitroom/rss-feeds",
        json={"name": "ISW Digest", "url": "https://www.understandingwar.org/rss.xml", "theater": "ukraine", "category": "osint"},
    )
    assert r_add.status_code == 200
    fid = r_add.json()["id"]

    r_tog = client.patch(f"/api/sitroom/rss-feeds/{fid}", json={"enabled": False})
    assert r_tog.status_code == 200
    assert r_tog.json()["enabled"] is False

    r_del = client.delete(f"/api/sitroom/rss-feeds/{fid}")
    assert r_del.status_code == 200

    # Mock YouTube Atom feed + AI analysis
    atom_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <yt:videoId>dQw4w9WgXcQ</yt:videoId>
        <title>Ukraine Frontline Logistics &amp; Iran Drone Analysis</title>
        <link rel="alternate" href="https://www.youtube.com/watch?v=dQw4w9WgXcQ"/>
        <published>2026-12-07T08:00:00+00:00</published>
      </entry>
    </feed>"""

    def fake_yt_get(url, headers=None, timeout=10):
        r = MagicMock()
        r.status_code = 200
        r.text = atom_xml
        return r

    monkeypatch.setattr(youtube_feed.requests, "get", fake_yt_get)
    r_yt = client.get("/api/sitroom/youtube")
    assert r_yt.status_code == 200
    vids = r_yt.json()["videos"]
    assert len(vids) >= 1

    database.save_core_settings(database.get_connection(db_file), {"gemini_api_key": "fake-key"})
    monkeypatch.setattr(ai_brief, "_fetch_video_oembed", lambda vid: {"title": "Defense Briefing", "channel_name": "Perun", "thumbnail_url": ""})
    monkeypatch.setattr(ai_brief, "_fetch_transcript_text", lambda vid: "Artillery shell production and drone attrition in Ukraine.")
    monkeypatch.setattr(
        ai_brief,
        "call_gemini_json",
        lambda *a, **kw: {
            "executive_summary": "Detailed overview of artillery and drone sustainment.",
            "theaters_covered": ["Ukraine", "Iran & Middle East"],
            "key_takeaways": ["Drone output scaling"],
            "escalation_signals": ["Winter energy grid strikes"],
            "market_angles": ["Defense industrial backlog"],
        },
    )

    r_an = client.post(
        "/api/sitroom/youtube/analyze",
        json={"url_or_id": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
    )
    assert r_an.status_code == 200, r_an.text
    assert r_an.json()["cached"] is False
    assert r_an.json()["video_id"] == "dQw4w9WgXcQ"
    assert r_an.json()["key_takeaways"] == ["Drone output scaling"]

    r_an2 = client.post(
        "/api/sitroom/youtube/analyze",
        json={"url_or_id": "dQw4w9WgXcQ"},
    )
    assert r_an2.status_code == 200
    assert r_an2.json()["cached"] is True


def test_sitroom_stale_while_error_and_sqlite_snapshot_persistence(sitroom_client, monkeypatch):
    from app.apps.sitroom import intel

    def ok_get(url, params=None, headers=None, timeout=10):
        resp = MagicMock()
        resp.status_code = 200
        if "geo/geo" in url:
            resp.json.return_value = _mock_gdelt_geo_response()
        elif "doc/doc" in url:
            resp.json.return_value = {
                "timeline": [{"data": [{"date": "20261206T000000Z", "value": 10}, {"date": "20261207T000000Z", "value": 22}]}]
            }
        else:
            resp.text = _mock_rss_xml(
                "Pyongyang ballistic missile drill near DMZ",
                "https://example.com/korea-snap",
            )
        return resp

    monkeypatch.setattr(intel.requests, "get", ok_get)
    monkeypatch.setattr(intel.yf, "download", lambda *a, **kw: pd.DataFrame())
    db_file, client = sitroom_client

    conn = database.get_connection(db_file)
    try:
        intel.warm_sitroom_caches(conn, gdelt_pace_seconds=0.0)
        snaps = conn.execute("SELECT cache_key FROM sitroom_snapshot_cache").fetchall()
        keys = {r["cache_key"] for r in snaps}
        assert "gdelt_geo:global:72h" in keys
        assert "rss_articles" in keys
    finally:
        conn.close()

    r1 = client.get("/api/sitroom/map?theater=global&window=72h")
    assert r1.status_code == 200
    assert r1.json()["gdelt_count"] >= 2
    assert r1.json()["osint_count"] >= 1

    # Clear RAM caches, simulate upstream 429 outage during refresh, then verify map read:
    # SQLite snapshots must preserve stale-while-error pins while marking degraded_sources.
    intel.invalidate_sitroom_intel_caches()

    def err_get(url, params=None, headers=None, timeout=10):
        resp = MagicMock()
        resp.status_code = 429
        resp.text = ""
        resp.json.return_value = {}
        return resp

    monkeypatch.setattr(intel.requests, "get", err_get)
    conn = database.get_connection(db_file)
    try:
        intel.warm_sitroom_caches(conn, gdelt_pace_seconds=0.0)
    finally:
        conn.close()

    r2 = client.get("/api/sitroom/map?theater=global&window=72h")
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2["gdelt_count"] >= 2
    assert body2["osint_count"] >= 1
    assert "gdelt_geo" in body2["degraded_sources"]
    assert "osint_rss" in body2["degraded_sources"]


def test_sitroom_warm_caches_and_429_short_circuit(sitroom_client, monkeypatch):
    from app.apps.sitroom import intel

    doc_calls = {"count": 0}

    def rate_limit_doc(url, params=None, headers=None, timeout=10):
        resp = MagicMock()
        if "doc/doc" in url:
            doc_calls["count"] += 1
            resp.status_code = 429
            resp.json.return_value = {}
            return resp
        resp.status_code = 200
        if "geo/geo" in url:
            resp.json.return_value = _mock_gdelt_geo_response()
        else:
            resp.text = _mock_rss_xml(
                "Tehran naval drill in Strait of Hormuz",
                "https://example.com/hormuz-warm",
            )
        return resp

    monkeypatch.setattr(intel.requests, "get", rate_limit_doc)
    monkeypatch.setattr(intel.yf, "download", lambda *a, **kw: pd.DataFrame())

    series, degraded = intel.fetch_gdelt_timeline("iran_me", timespan="7d", force=True)
    assert degraded is True
    assert series == []
    assert doc_calls["count"] == 1  # skipped timelinetone after 429 on timelinevolraw

    intel.invalidate_sitroom_intel_caches()
    db_file, _ = sitroom_client
    conn = database.get_connection(db_file)
    try:
        summary = intel.warm_sitroom_caches(conn, gdelt_pace_seconds=0.0)
        assert summary["ok"] is True
        assert summary["rss_count"] >= 1
        assert summary["gdelt_geo_count"] >= 2
        assert summary["theaters_count"] == 8
    finally:
        conn.close()


def test_theater_detail_is_cache_first_and_gdelt_respects_429_cooldown(sitroom_client, monkeypatch):
    from app.apps.sitroom import intel

    gdelt_queries = []

    def scoped_get(url, params=None, headers=None, timeout=10):
        resp = MagicMock()
        if "doc/doc" in url or "geo/geo" in url:
            gdelt_queries.append((params or {}).get("query", ""))
            resp.status_code = 200
            resp.json.return_value = {
                "timeline": [{"data": [{"date": "20261206T000000Z", "value": 12}, {"date": "20261207T000000Z", "value": 24}]}]
            }
            return resp
        resp.status_code = 200
        resp.text = _mock_rss_xml(
            "Tehran missile alert near Natanz",
            "https://example.com/iran-scoped",
        )
        return resp

    monkeypatch.setattr(intel.requests, "get", scoped_get)
    _, client = sitroom_client

    r = client.get("/api/sitroom/theaters/iran_me")
    assert r.status_code == 200, r.text
    assert gdelt_queries == []  # interactive read never blocks on live GDELT HTTP calls

    # Direct background GDELT fetcher populates timeline, then enforces 429 cooldown across theaters
    ok_series, ok_deg = intel.fetch_gdelt_timeline("iran_me", timespan="7d", force=True)
    assert ok_deg is False and len(ok_series) == 2

    http_calls = {"doc_or_geo": 0}

    def throttle_get(url, params=None, headers=None, timeout=10):
        resp = MagicMock()
        if "doc/doc" in url or "geo/geo" in url:
            http_calls["doc_or_geo"] += 1
            resp.status_code = 429
            resp.json.return_value = {}
            return resp
        resp.status_code = 200
        resp.text = ""
        return resp

    monkeypatch.setattr(intel.requests, "get", throttle_get)
    series1, deg1 = intel.fetch_gdelt_timeline("iran_me", timespan="7d", force=True)
    assert deg1 is True and len(series1) == 2  # stale-while-error preserved prior good timeline
    assert http_calls["doc_or_geo"] == 1

    series2, deg2 = intel.fetch_gdelt_timeline("ukraine", timespan="7d", force=True)
    assert deg2 is True and series2 == []
    assert http_calls["doc_or_geo"] == 1  # cooldown short-circuited ukraine with 0 HTTP calls


def test_gazetteer_specificity_severity_critical_and_feed_cap(sitroom_client, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.apps.sitroom import intel, theaters

    # City/site must beat country centroid
    geo = theaters.geocode_text("Drone strike hits Isfahan facility in Iran", "iran_me")
    assert geo is not None
    assert geo[2] == "Isfahan, Iran"
    assert abs(geo[0] - 32.65) < 0.05

    # Critical kinetic/maritime headline triggers critical severity even on 1 RSS report
    sc, sev = theaters.score_severity("Ballistic missile strike hits target near Strait of Hormuz")
    assert sev == "critical"
    assert sc >= 78

    # Per-feed ingestion caps at 20 and drops articles older than 14 days
    now = datetime.now(timezone.utc)
    recent_pub = (now - timedelta(hours=3)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    old_pub = (now - timedelta(days=30)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    items_xml = []
    for i in range(25):
        items_xml.append(
            f"<item><title>Ukraine missile strike report #{i}</title>"
            f"<link>https://example.com/u/{i}</link>"
            f"<description>Frontline strike near Pokrovsk</description>"
            f"<pubDate>{recent_pub}</pubDate></item>"
        )
    items_xml.append(
        f"<item><title>Stale Ukraine archive essay</title>"
        f"<link>https://example.com/u/old</link>"
        f"<description>Old war analysis</description>"
        f"<pubDate>{old_pub}</pubDate></item>"
    )
    rss_xml = f"<rss version='2.0'><channel>{''.join(items_xml)}</channel></rss>"

    resp = MagicMock()
    resp.status_code = 200
    resp.text = rss_xml
    monkeypatch.setattr(intel.requests, "get", lambda *a, **kw: resp)

    parsed, degraded = intel._fetch_single_rss_feed({
        "id": 99,
        "name": "Test Feed",
        "url": "https://example.com/rss",
        "theater": "ukraine",
        "category": "wire",
    })
    assert degraded is False
    assert len(parsed) == 20
    assert all("Stale Ukraine archive essay" != a["title"] for a in parsed)


def test_sitroom_overlays_watch_rules_and_daily_metrics(sitroom_client, monkeypatch):
    from app.apps.sitroom import intel

    def mock_get(url, params=None, headers=None, timeout=10):
        resp = MagicMock()
        if "doc/doc" in url:
            resp.status_code = 429
            resp.json.return_value = {}
            return resp
        if "geo/geo" in url:
            resp.status_code = 200
            resp.json.return_value = _mock_gdelt_geo_response()
            return resp
        resp.status_code = 200
        resp.text = _mock_rss_xml(
            "Missile strike reported near Strait of Hormuz",
            "https://example.com/hormuz-watch",
        )
        return resp

    monkeypatch.setattr(intel.requests, "get", mock_get)
    db_file, client = sitroom_client

    # Overlays in map response
    r_glob = client.get("/api/sitroom/map?theater=global&window=72h")
    assert r_glob.status_code == 200
    assert len(r_glob.json()["overlays"]) == 6

    r_iran = client.get("/api/sitroom/map?theater=iran_me&window=72h")
    assert r_iran.status_code == 200
    assert all(ov["theater"] == "iran_me" for ov in r_iran.json()["overlays"])

    # Watch alerts match seeded Strait of Hormuz rule + CRUD add/toggle/delete
    r_w = client.get("/api/sitroom/watches")
    assert r_w.status_code == 200
    wbody = r_w.json()
    assert len(wbody["rules"]) == 5
    assert wbody["total_matches"] >= 1
    assert any(m["keyword"] == "Strait of Hormuz" for m in wbody["matches"])

    r_add = client.post(
        "/api/sitroom/watches",
        json={"keyword": "Bushehr", "theater": "iran_me", "min_severity": "elevated"},
    )
    assert r_add.status_code == 200
    rid = r_add.json()["id"]
    assert client.patch(f"/api/sitroom/watches/{rid}", json={"enabled": False}).json()["enabled"] is False
    assert client.delete(f"/api/sitroom/watches/{rid}").status_code == 200

    # Local daily metrics persisted and served as timeline_source='local_history' when GDELT is 429
    r_det = client.get("/api/sitroom/theaters/iran_me")
    assert r_det.status_code == 200
    assert r_det.json()["timeline_source"] == "local_history"
    assert len(r_det.json()["timeline"]) >= 1


def test_sitroom_global_morning_brief_pdb(sitroom_client, monkeypatch):
    from app.apps.sitroom import ai_brief, intel

    def mock_get(url, params=None, headers=None, timeout=10):
        resp = MagicMock()
        resp.status_code = 200
        if "doc/doc" in url:
            resp.json.return_value = {"timeline": [{"data": [{"date": "20261207T000000Z", "value": 25}]}]}
        else:
            resp.text = _mock_rss_xml(
                "Ballistic missile drill triggers alert in Pyongyang",
                "https://example.com/korea-pdb",
            )
        return resp

    monkeypatch.setattr(intel.requests, "get", mock_get)
    monkeypatch.setattr(intel.yf, "download", lambda *a, **kw: pd.DataFrame())

    db_file, client = sitroom_client
    conn = database.get_connection(db_file)
    try:
        _require_stocks_table(conn)
        database.save_core_settings(conn, {"gemini_api_key": "fake-key"})
        conn.execute(
            "INSERT INTO stocks (symbol, yahoo_symbol, name, price, sector, industry, is_benchmark, in_watchlist) VALUES ('LMT', 'LMT', 'Lockheed Martin', 510.0, 'Industrials', 'Aerospace & Defense', 0, 1)"
        )
        conn.execute(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, notes, updated_at) VALUES ('LMT', 5, 470.0, '', '2026-12-07T00:00:00Z')"
        )
        conn.commit()
    finally:
        conn.close()

    calls = {"n": 0}

    def fake_pdb(*a, **kw):
        calls["n"] += 1
        return {
            "headline": "Korea Missile Test & Hormuz Shipping Risks Dominate Watch",
            "overall_posture": "HIGH",
            "executive_summary": "Escalation indicators elevated across Korea and Gulf transit lanes.",
            "theater_bullets": [
                {"theater": "Korean Peninsula", "status": "HIGH", "summary": "Ballistic launch activity."},
                {"theater": "Iran & Middle East", "status": "ELEVATED", "summary": "Hormuz patrols active."},
            ],
            "top_escalation_risks": ["Further DPRK ICBM launch", "Red Sea shipping attacks"],
            "portfolio_action_notes": ["LMT acts as defense tailwind hedge"],
            "watch_next_24h": ["Allied naval readiness advisories"],
            "confidence_note": "Synthesized from live OSINT wires.",
        }

    monkeypatch.setattr(ai_brief, "call_gemini_json", fake_pdb)

    r1 = client.post("/api/sitroom/global-brief")
    assert r1.status_code == 200, r1.text
    b1 = r1.json()
    assert b1["cached"] is False
    assert b1["overall_posture"] == "HIGH"
    assert len(b1["theater_bullets"]) == 2
    assert b1["portfolio_action_notes"] == ["LMT acts as defense tailwind hedge"]
    assert calls["n"] == 1

    r2 = client.post("/api/sitroom/global-brief")
    assert r2.status_code == 200
    assert r2.json()["cached"] is True
    assert calls["n"] == 1


def test_sitroom_background_refresh_and_feed_health(sitroom_client, monkeypatch):
    import time
    from app.apps.sitroom import intel

    def mixed_rss_get(url, params=None, headers=None, timeout=10):
        resp = MagicMock()
        if "kyivindependent.com" in url:
            resp.status_code = 500
            resp.text = ""
            return resp
        resp.status_code = 200
        resp.text = _mock_rss_xml(
            "Tehran missile alert near Natanz and Strait of Hormuz",
            "https://example.com/refresh-iran",
        )
        return resp

    monkeypatch.setattr(intel.requests, "get", mixed_rss_get)
    monkeypatch.setattr(intel.yf, "download", lambda *a, **kw: pd.DataFrame())
    _, client = sitroom_client

    r_start = client.post("/api/sitroom/refresh?include_gdelt=false&include_market=true")
    assert r_start.status_code == 200, r_start.text

    status = None
    for _ in range(50):
        r_st = client.get("/api/sitroom/refresh-status")
        assert r_st.status_code == 200
        status = r_st.json()
        if not status["running"]:
            break
        time.sleep(0.05)

    assert status is not None
    assert status["running"] is False
    assert status["stage"] == "done"
    assert status["feeds_ok"] >= 1
    assert status["feeds_failed"] == 1
    assert status["last_rss_at"] is not None
    assert status["revision"] >= 1

    r_feeds = client.get("/api/sitroom/rss-feeds")
    assert r_feeds.status_code == 200
    feeds = r_feeds.json()
    assert any(f["last_status"] == "ok" for f in feeds)
    assert any("kyivindependent.com" in f["url"] and f["last_status"] == "error" for f in feeds)

    # Interactive reads across every SitRoom endpoint must make 0 live HTTP calls once warm
    def forbid_http(*a, **kw):
        raise AssertionError("Should not make live HTTP calls on cache-first read")

    monkeypatch.setattr(intel.requests, "get", forbid_http)
    assert client.get("/api/sitroom/theaters/iran_me").status_code == 200
    assert client.get("/api/sitroom/map?theater=global&window=72h").status_code == 200
    assert client.get("/api/sitroom/flashpoints").status_code == 200
    assert client.get("/api/sitroom/news").status_code == 200


def test_sitroom_polymarket_parsing_cache_first_and_ai_prompt(sitroom_client, monkeypatch):
    import time
    from app.apps.sitroom import ai_brief, intel, polymarket

    sample_events = [
        {
            "id": "ev_hormuz",
            "slug": "strait-of-hormuz-closure-2026",
            "title": "Iran closes Strait of Hormuz in 2026?",
            "description": "Maritime shipping disruption near Iran and Persian Gulf.",
            "markets": [
                {
                    "id": "m_hormuz_1",
                    "question": "Will Iran close the Strait of Hormuz before 2027?",
                    "groupItemTitle": "Before 2027",
                    "outcomes": '["Yes", "No"]',
                    "outcomePrices": '["0.34", "0.66"]',
                    "oneDayPriceChange": 0.065,
                    "volume24hr": 420000.0,
                    "volumeNum": 2800000.0,
                    "liquidityNum": 150000.0,
                    "active": True,
                    "closed": False,
                },
                {
                    "id": "m_hormuz_old",
                    "question": "Before Dec 2026?",
                    "groupItemTitle": "Dec 2026",
                    "outcomes": '["Yes", "No"]',
                    "outcomePrices": '["0.005", "0.995"]',
                    "oneDayPriceChange": -0.01,
                    "volume24hr": 900000.0,
                    "volumeNum": 1000000.0,
                    "liquidityNum": 50000.0,
                    "active": True,
                    "closed": False,
                },
            ],
        },
        {
            "id": "ev_ukraine",
            "slug": "russia-ukraine-ceasefire-2026",
            "title": "Russia-Ukraine ceasefire in 2026?",
            "description": "Ceasefire negotiations in Kyiv and Moscow.",
            "markets": [
                {
                    "id": "m_ukr_1",
                    "question": "Will Russia and Ukraine reach a ceasefire in 2026?",
                    "outcomes": ["Yes", "No"],
                    "outcomePrices": ["0.285", "0.715"],
                    "oneDayPriceChange": -0.092,
                    "volume24hr": 650000.0,
                    "volumeNum": 5100000.0,
                    "liquidityNum": 210000.0,
                    "active": True,
                    "closed": False,
                }
            ],
        },
        {
            "id": "ev_taiwan",
            "slug": "china-taiwan-blockade-2026",
            "title": "China military blockade of Taiwan?",
            "description": "PLA naval blockade around Taipei.",
            "markets": [
                {
                    "id": "m_tw_1",
                    "question": "Will China impose a naval blockade on Taiwan?",
                    "outcomes": '["Yes", "No"]',
                    "outcomePrices": '["0.14", "0.86"]',
                    "oneDayPriceChange": 0.02,
                    "volume24hr": 180000.0,
                    "volumeNum": 950000.0,
                    "liquidityNum": 90000.0,
                    "active": True,
                    "closed": False,
                }
            ],
        },
    ]

    def fake_rss_get(url, params=None, headers=None, timeout=10):
        resp = MagicMock()
        resp.status_code = 200
        resp.text = _mock_rss_xml(
            "Tehran warns on Hormuz shipping after drone alert",
            "https://example.com/pm-hormuz",
        )
        return resp

    def fake_gamma_get(url, params=None, headers=None, timeout=10):
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = sample_events
        return resp

    monkeypatch.setattr(intel.requests, "get", fake_rss_get)
    monkeypatch.setattr(polymarket.requests, "get", fake_gamma_get)
    monkeypatch.setattr(intel.yf, "download", lambda *a, **kw: pd.DataFrame())

    db_file, client = sitroom_client
    database.save_core_settings(database.get_connection(db_file), {"gemini_api_key": "fake-key"})

    r_ref = client.post("/api/sitroom/refresh?include_gdelt=false&include_market=true")
    assert r_ref.status_code == 200

    status = None
    for _ in range(50):
        status = client.get("/api/sitroom/refresh-status").json()
        if not status["running"]:
            break
        time.sleep(0.05)

    assert status is not None and status["stage"] == "done"
    assert status["polymarket_count"] == 3
    assert status["last_polymarket_at"] is not None

    # Verify cache-first guarantees: forbid ALL outbound HTTP calls now
    def forbid_http(*a, **kw):
        raise AssertionError("Should not make live HTTP calls on cache-first read")

    monkeypatch.setattr(intel.requests, "get", forbid_http)
    monkeypatch.setattr(polymarket.requests, "get", forbid_http)

    r_all = client.get("/api/sitroom/prediction-markets")
    assert r_all.status_code == 200, r_all.text
    pm_all = r_all.json()
    assert pm_all["total"] == 3
    assert pm_all["movers"][0]["event_id"] == "ev_ukraine"
    assert pm_all["movers"][0]["change_24h_pts"] == pytest.approx(-9.2)

    r_iran = client.get("/api/sitroom/prediction-markets?theater=iran_me")
    assert r_iran.status_code == 200
    assert r_iran.json()["total"] == 1
    hormuz = r_iran.json()["markets"][0]
    assert hormuz["yes_prob"] == pytest.approx(34.0)
    assert hormuz["change_24h_pts"] == pytest.approx(6.5)
    assert hormuz["outcome_label"] == "Before 2027"

    r_det = client.get("/api/sitroom/theaters/iran_me")
    assert r_det.status_code == 200
    assert len(r_det.json()["prediction_markets"]) == 1
    assert r_det.json()["prediction_markets"][0]["event_id"] == "ev_hormuz"

    seen_prompts = []

    def fake_gemini(api_key, prompt, temperature=0.2, timeout=45):
        seen_prompts.append(prompt)
        return {
            "headline": "Hormuz Transit Risk Priced Higher",
            "threat_level": "HIGH",
            "escalation_trajectory": "Escalating",
            "executive_summary": "Crowd odds on Hormuz closure rose +6.5 pts alongside Gulf drone alerts.",
            "key_developments": ["Hormuz odds up 6.5 pts to 34%"],
            "watchouts_72h": ["Naval escort delays"],
            "market_implications": ["Upside risk to crude volatility"],
            "confidence_note": "Synthesized from OSINT and Polymarket odds.",
        }

    monkeypatch.setattr(ai_brief, "call_gemini_json", fake_gemini)
    r_sr = client.post("/api/sitroom/theaters/iran_me/sitrep")
    assert r_sr.status_code == 200, r_sr.text
    assert seen_prompts and "YES 34.0%" in seen_prompts[0]
    assert "Strait of Hormuz" in seen_prompts[0]


def test_sitroom_local_osint_triage_and_cache(sitroom_client, monkeypatch):
    from app.apps.sitroom import ai_brief

    db_file, client = sitroom_client

    r0 = client.get("/api/sitroom/local-triage")
    assert r0.status_code == 200
    assert r0.json()["triage"] is None

    conn = database.get_connection(db_file)
    try:
        conn.execute(
            "INSERT INTO sitroom_watch_rules (keyword, theater, min_severity, enabled, created_at) "
            "VALUES ('hormuz', 'iran_me', 'high', 1, '2026-12-08T00:00:00Z')"
        )
        conn.commit()
    finally:
        conn.close()

    monkeypatch.setattr(
        ai_brief,
        "fetch_osint_news",
        lambda conn, theater="all", category="all", q="", force=False: (
            [
                {"title": "Tanker rerouted near Strait of Hormuz", "theater": "iran_me", "severity": "high", "publisher": "Wire A", "location_name": "Strait of Hormuz"},
                {"title": "Maritime advisory issued in Hormuz corridor", "theater": "iran_me", "severity": "elevated", "publisher": "Wire B", "location_name": "Hormuz"},
            ],
            [],
            "2026-12-08T00:00:00Z",
        ),
    )
    monkeypatch.setattr(
        ai_brief,
        "call_local_loaded_json",
        lambda conn, prompt, temperature=0.15, timeout=75, **_kw: (
            {
                "clusters": [
                    {
                        "headline": "Strait of Hormuz Tanker Disruption",
                        "theater": "iran_me",
                        "severity": "high",
                        "escalation_score": 78,
                        "actors": ["IRGC Navy", "Commercial Tankers"],
                        "locations": ["Strait of Hormuz"],
                        "source_count": 2,
                        "summary": "Two wire sources report commercial shipping advisories near Hormuz.",
                    }
                ],
                "watch_triage": [
                    {
                        "rule_keyword": "hormuz",
                        "urgency": "high",
                        "rationale": "Multiple dispatches confirm shipping disruption in the Hormuz corridor.",
                    }
                ],
            },
            "local:Phi-4-mini-instruct",
        ),
    )

    r_post = client.post("/api/sitroom/local-triage?force=true")
    assert r_post.status_code == 200, r_post.text
    triage = r_post.json()
    assert triage["model_used"] == "local:Phi-4-mini-instruct"
    assert triage["total_articles_scanned"] == 2
    assert triage["deduped_count"] == 1
    assert triage["clusters"][0]["escalation_score"] == 78
    assert triage["watch_triage"][0]["rule_keyword"] == "hormuz"
    assert triage["cached"] is False

    r_get = client.get("/api/sitroom/local-triage")
    assert r_get.status_code == 200
    assert r_get.json()["triage"]["cached"] is True
    assert len(r_get.json()["triage"]["clusters"]) == 1


def test_sitroom_local_triage_job_regenerates_sitreps_and_global_brief(sitroom_client, monkeypatch):
    from app.apps.sitroom import ai_brief
    from app.core import llm, scheduler

    db_file, _ = sitroom_client
    llm.reset_local_llm_contention_state()

    conn = database.get_connection(db_file)
    try:
        # Remove Gemini API key to ensure local_only SitRep + Global Brief require zero cloud keys
        database.save_core_settings(
            conn,
            {
                "gemini_api_key": "",
                "local_llm_enabled": True,
                "local_llm_url": "http://127.0.0.1:11434",
                "local_llm_model": "gemma4:e4b",
            },
        )
    finally:
        conn.close()

    monkeypatch.setattr(
        ai_brief,
        "fetch_osint_news",
        lambda conn, theater="all", category="all", q="", force=False: (
            [{"title": "Shipping lane alert near Hormuz", "theater": "iran_me", "severity": "high", "severity_score": 80, "publisher": "Wire A", "location_name": "Hormuz"}],
            [],
            "2026-12-10T00:00:00Z",
        ),
    )
    monkeypatch.setattr(
        ai_brief,
        "get_theater_detail",
        lambda conn, theater_id, force=False: {
            "summary": {
                "theater": theater_id,
                "name": theater_id,
                "escalation_score": 68,
                "alert_level": "HIGH",
                "surge_pct_24h": 42.0,
                "avg_tone": -3.1,
            },
            "articles": [{"title": "Naval standoff reported", "severity": "high", "publisher": "Wire", "location_name": "Hormuz"}],
            "events": [{"title": "Vessel advisory", "severity": "high", "mention_count": 4, "location_name": "Hormuz"}],
        },
    )
    monkeypatch.setattr(
        ai_brief,
        "get_flashpoints_radar",
        lambda conn, force=False: {
            "alerts": [
                {"name": "Iran & Middle East", "alert_level": "HIGH", "escalation_score": 68, "surge_pct_24h": 42.0, "top_headlines": ["Naval standoff"]}
            ]
        },
    )
    monkeypatch.setattr(
        ai_brief,
        "get_market_impact",
        lambda conn, force=False: {"proxies": [{"symbol": "CL=F", "name": "WTI", "price": 76.2, "change_pct": 0.02}], "portfolio_exposures": []},
    )
    monkeypatch.setattr(
        ai_brief,
        "get_polymarket_payload",
        lambda conn, theater="all", limit=8, force=False: {"markets": [], "movers": []},
    )

    def _fake_local_json(conn, prompt, temperature=0.2, timeout=75, **_kw):
        if "deduplicating" in prompt.lower() or "triage" in prompt.lower():
            return (
                {"clusters": [{"headline": "Hormuz Alert", "theater": "iran_me", "severity": "high", "escalation_score": 70, "actors": [], "locations": [], "source_count": 2, "summary": "Test"}], "watch_triage": []},
                "local:gemma4:e4b",
            )
        if "president's daily brief" in prompt.lower():
            return (
                {
                    "headline": "Local Global Morning Brief",
                    "overall_posture": "HIGH",
                    "executive_summary": "Hormuz activity remains elevated.",
                    "theater_bullets": [{"theater": "Iran & ME", "status": "HIGH", "summary": "Maritime alerts active."}],
                    "top_escalation_risks": ["Tanker interdiction"],
                    "portfolio_action_notes": ["Watch energy exposure"],
                    "watch_next_24h": ["Monitor chokepoints"],
                    "confidence_note": "Local Gemma 4 test",
                },
                "local:gemma4:e4b",
            )
        return (
            {
                "headline": "Local Theater SitRep",
                "threat_level": "HIGH",
                "escalation_trajectory": "Volatile / Holding",
                "executive_summary": "Regional posture stable at elevated level.",
                "key_developments": ["Naval advisories updated."],
                "watchouts_72h": ["Watch strait transit."],
                "market_implications": ["Crude sensitivity remains bid."],
                "confidence_note": "Local Gemma 4 test",
            },
            "local:gemma4:e4b",
        )

    monkeypatch.setattr(ai_brief, "call_local_loaded_json", _fake_local_json)

    res = scheduler.execute_job_sync("sitroom_local_triage", manual=True)
    assert res["status"] == "ok", res
    assert "SitRep" in res["telemetry"]["last_summary"]
    assert "Global Brief" in res["telemetry"]["last_summary"]

    # Confirm sitrep cache rows persisted with local:gemma4:e4b model
    conn = database.get_connection(db_file)
    try:
        global_sr = ai_brief.get_cached_sitrep(conn, "global")
        assert global_sr is not None
        assert global_sr["model"] == "local:gemma4:e4b"
        pdb = ai_brief.get_cached_global_brief(conn)
        assert pdb is not None
        assert pdb["model"] == "local:gemma4:e4b"
        iran_sr = ai_brief.get_cached_sitrep(conn, "iran_me")
        assert iran_sr is not None
        assert iran_sr["model"] == "local:gemma4:e4b"
    finally:
        conn.close()


def test_sitroom_americas_us_theaters_custom_crud_and_emerging_discovery(sitroom_client, monkeypatch):
    from app.apps.sitroom import ai_brief, intel, theaters

    db_file, client = sitroom_client

    # 1. Americas / LatAm and US Domestic classification & geocoding
    assert theaters.classify_theater("Venezuela troops deploy near Essequibo border with Guyana") == "americas_latam"
    assert theaters.classify_theater("CISA warns of US power grid cyberattack after blackout alert") == "us_domestic"
    geo_sa = theaters.geocode_text("Panama Canal shipping queue expands")
    assert geo_sa is not None and geo_sa[2] == "Panama Canal"
    geo_us = theaters.geocode_text("Texas National Guard deployment at El Paso")
    assert geo_us is not None and "El Paso" in geo_us[2]

    # Built-in theaters include americas_latam and us_domestic cleanly
    ths = client.get("/api/sitroom/theaters").json()
    tids = {t["id"] for t in ths}
    assert "americas_latam" in tids
    assert "us_domestic" in tids

    # 2. Custom theater CRUD + dynamic classification + detail + flashpoints + delete
    r_create = client.post(
        "/api/sitroom/theaters/custom",
        json={
            "name": "Arctic Shipping Corridor",
            "short_name": "Arctic",
            "description": "High-north icebreaker & Svalbard sea-lane confrontations.",
            "center_lat": 74.5,
            "center_lng": 25.0,
            "keywords": ["arctic", "svalbard", "northern sea route", "icebreaker"],
        },
    )
    assert r_create.status_code == 200, r_create.text
    created = r_create.json()
    cid = created["id"]
    assert cid == "custom_arctic_shipping_corridor"
    assert created["is_custom"] is True

    # Classify an incoming RSS feed headline against custom theater
    conn = database.get_connection(db_file)
    try:
        custom_list = theaters.list_custom_theaters(conn)
        assert theaters.classify_theater(
            "Russian nuclear icebreaker escort blocked near Svalbard waters in Arctic patrol",
            custom_theaters=custom_list,
        ) == cid
    finally:
        conn.close()

    # Custom theater appears in /theaters, /flashpoints, and /theaters/{cid}
    assert any(t["id"] == cid and t["is_custom"] is True for t in client.get("/api/sitroom/theaters").json())
    fp = client.get("/api/sitroom/flashpoints").json()
    assert any(a["theater"] == cid and a["is_custom"] is True for a in fp["alerts"])
    det = client.get(f"/api/sitroom/theaters/{cid}")
    assert det.status_code == 200
    assert det.json()["summary"]["name"] == "Arctic Shipping Corridor"

    # 3. Emerging flashpoint discovery parsed inside local-triage
    monkeypatch.setattr(
        ai_brief,
        "fetch_osint_news",
        lambda conn, theater="all", category="all", q="", force=False: (
            [{"title": "Greenland & Arctic strait dispute deepens", "theater": "global", "severity": "high", "publisher": "Wire", "location_name": "Greenland"}],
            [],
            "2026-12-10T00:00:00Z",
        ),
    )
    monkeypatch.setattr(
        ai_brief,
        "call_local_loaded_json",
        lambda conn, prompt, temperature=0.15, timeout=75, **_kw: (
            {
                "clusters": [
                    {
                        "headline": "Greenland / High North Security Alert",
                        "theater": "global",
                        "severity": "high",
                        "escalation_score": 66,
                        "actors": ["NATO", "Russia"],
                        "locations": ["Greenland"],
                        "source_count": 3,
                        "summary": "Multiple naval patrols reported near Greenland.",
                    }
                ],
                "watch_triage": [],
                "emerging_theaters": [
                    {
                        "suggested_id": "greenland_high_north",
                        "name": "Greenland & High North",
                        "short_name": "Greenland",
                        "center_lat": 71.7,
                        "center_lng": -42.6,
                        "keywords": ["greenland", "thule", "pituffik", "giuk gap"],
                        "severity": "high",
                        "source_count": 3,
                        "rationale": "3 dispatches show naval patrol buildup around GIUK Gap and Greenland.",
                    }
                ],
            },
            "local:gemma4:e4b",
        ),
    )
    r_tr = client.post("/api/sitroom/local-triage?force=true")
    assert r_tr.status_code == 200, r_tr.text
    tr_body = r_tr.json()
    assert len(tr_body["emerging_theaters"]) == 1
    assert tr_body["emerging_theaters"][0]["suggested_id"] == "custom_greenland_high_north"
    assert tr_body["emerging_theaters"][0]["name"] == "Greenland & High North"

    # Delete custom theater cleans up
    r_del = client.delete(f"/api/sitroom/theaters/custom/{cid}")
    assert r_del.status_code == 200
    assert r_del.json()["deleted"] is True
    assert client.get(f"/api/sitroom/theaters/{cid}").status_code == 404


def test_sitroom_threat_crosscheck_triangulation_verdicts_and_degradation(sitroom_client, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.apps.sitroom import crosscheck, intel, polymarket

    _, client = sitroom_client

    today_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    old_iso = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%d")

    state_rss = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item><title>Iran - Level 4: Do Not Travel</title><link>https://travel.state.gov/iran</link><pubDate>Thu, 10 Dec 2026 12:00:00 GMT</pubDate></item>
      <item><title>Ukraine - Level 4: Do Not Travel</title><link>https://travel.state.gov/ukraine</link><pubDate>Thu, 10 Dec 2026 12:00:00 GMT</pubDate></item>
      <item><title>Japan - Level 1: Exercise Normal Precautions</title><link>https://travel.state.gov/japan</link><pubDate>Thu, 10 Dec 2026 12:00:00 GMT</pubDate></item>
    </channel></rss>"""

    gdacs_rss = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0" xmlns:gdacs="http://www.gdacs.org"><channel>
      <item>
        <title>Orange earthquake alert in Iran</title>
        <link>https://www.gdacs.org/report/1</link>
        <gdacs:country>Iran</gdacs:country>
        <gdacs:alertlevel>Orange</gdacs:alertlevel>
      </item>
    </channel></rss>"""

    reliefweb_json = {
        "data": [
            {
                "fields": {
                    "title": "Humanitarian Situation Report: Lebanon and Iran Border",
                    "url": "https://reliefweb.int/report/1",
                    "date": {"created": f"{today_iso}T08:00:00+00:00"},
                    "country": [{"name": "Lebanon", "iso3": "LBN"}, {"name": "Iran", "iso3": "IRN"}],
                }
            },
            {
                "fields": {
                    "title": "Middle East Emergency Medical Logistics Update",
                    "url": "https://reliefweb.int/report/2",
                    "date": {"created": f"{today_iso}T09:00:00+00:00"},
                    "country": [{"name": "Israel", "iso3": "ISR"}],
                }
            },
            {
                "fields": {
                    "title": "Regional Escalation Aid Readiness Bulletin",
                    "url": "https://reliefweb.int/report/3",
                    "date": {"created": f"{today_iso}T10:00:00+00:00"},
                    "country": [{"name": "Yemen", "iso3": "YEM"}],
                }
            },
        ]
    }

    cisa_json = {
        "vulnerabilities": [
            {"cveID": "CVE-2026-1001", "vendorProject": "Cisco", "product": "IOS", "dateAdded": today_iso, "knownRansomwareCampaignUse": "Known"},
            {"cveID": "CVE-2026-1002", "vendorProject": "Ivanti", "product": "VPN", "dateAdded": today_iso, "knownRansomwareCampaignUse": "Unknown"},
            {"cveID": "CVE-2026-1003", "vendorProject": "Fortinet", "product": "FortiOS", "dateAdded": today_iso, "knownRansomwareCampaignUse": "Known"},
            {"cveID": "CVE-2025-0001", "vendorProject": "OldVendor", "product": "OldApp", "dateAdded": old_iso, "knownRansomwareCampaignUse": "Unknown"},
        ]
    }

    def fake_cc_get(url, headers=None, timeout=8, **_kw):
        r = MagicMock()
        r.status_code = 200
        if "travel.state.gov" in url:
            r.text = state_rss
        elif "gdacs.org" in url:
            r.text = gdacs_rss
        elif "reliefweb.int" in url:
            r.json.return_value = reliefweb_json
        elif "cisa.gov" in url:
            r.json.return_value = cisa_json
        else:
            r.status_code = 404
            r.text = ""
        return r

    monkeypatch.setattr(crosscheck.requests, "get", fake_cc_get)
    monkeypatch.setattr(
        crosscheck,
        "get_polymarket_payload",
        lambda conn, theater="all", limit=12, force=False: {
            "markets": (
                [
                    {"title": "Hormuz closure before Q2?", "yes_prob": 72.0, "change_24h_pts": 8.0},
                    {"title": "Israel-Hezbollah escalation?", "yes_prob": 64.0, "change_24h_pts": 5.0},
                ]
                if theater in ("iran_me", "global")
                else []
            )
        },
    )
    monkeypatch.setattr(
        crosscheck,
        "get_market_impact",
        lambda conn, force=False: {
            "proxies": [
                {"symbol": "^VIX", "price": 24.5, "change_pct": 0.06, "theaters": ["global", "iran_me", "us_domestic"]},
                {"symbol": "BZ=F", "price": 86.2, "change_pct": 0.032, "theaters": ["iran_me", "ukraine"]},
            ]
        },
    )
    monkeypatch.setattr(
        crosscheck,
        "get_theater_summaries",
        lambda conn, force=False: [
            {
                "id": "global",
                "name": "Global Overview",
                "escalation_score": 68,
                "alert_level": "HIGH",
                "events_24h": 18,
                "surge_pct_24h": 32.0,
            },
            {
                "id": "iran_me",
                "name": "Iran & Middle East",
                "escalation_score": 71,
                "alert_level": "HIGH",
                "events_24h": 14,
                "surge_pct_24h": 45.0,
            },
            {
                "id": "us_domestic",
                "name": "US Domestic & Infrastructure",
                "escalation_score": 34,
                "alert_level": "WATCH",
                "events_24h": 4,
                "surge_pct_24h": -5.0,
            },
        ],
    )

    # 1. Iran & ME triangulation combines all 4 pillars and external sources
    r_iran = client.get("/api/sitroom/threat-crosscheck?theater=iran_me&force=true")
    assert r_iran.status_code == 200, r_iran.text
    iran_cc = r_iran.json()
    assert iran_cc["theater"] == "iran_me"
    assert iran_cc["media_score"] == 71
    assert iran_cc["external_consensus_score"] is not None
    assert iran_cc["verdict"] == "CONFIRMED_HIGH"
    assert [p["key"] for p in iran_cc["pillars"]] == ["media", "polymarket", "markets", "external"]
    assert all(p["available"] for p in iran_cc["pillars"])
    src_ids = {s["id"]: s for s in iran_cc["external_sources"]}
    assert src_ids["state_dept"]["badge"] == "Level 4"
    assert src_ids["reliefweb"]["badge"] == "3 reports"
    assert "Orange" in src_ids["gdacs"]["badge"]
    assert "cisa_kev" not in src_ids

    # 2. US Domestic includes CISA KEV 14d metrics
    r_us = client.get("/api/sitroom/threat-crosscheck?theater=us_domestic")
    assert r_us.status_code == 200
    us_cc = r_us.json()
    us_srcs = {s["id"]: s for s in us_cc["external_sources"]}
    assert "cisa_kev" in us_srcs
    assert us_srcs["cisa_kev"]["badge"] == "3 in 14d"
    assert "2 ransomware-linked" in us_srcs["cisa_kev"]["summary"]

    # 3. Overview endpoint returns global_check + regional theaters; unknown theater returns 404
    r_ov = client.get("/api/sitroom/threat-crosscheck/overview")
    assert r_ov.status_code == 200
    ov = r_ov.json()
    assert ov["global_check"]["theater"] == "global"
    assert any(t["theater"] == "iran_me" for t in ov["theaters"])
    assert client.get("/api/sitroom/threat-crosscheck?theater=nonexistent").status_code == 404

    # 4. Verdict classifier covers all divergence & alignment states
    assert crosscheck._classify_verdict(82, 42, 60, "Test")[0] == "MEDIA_NOISE"
    assert crosscheck._classify_verdict(28, 66, 49, "Test")[0] == "SILENT_BUILDUP"
    assert crosscheck._classify_verdict(72, 68, 70, "Test")[0] == "CONFIRMED_HIGH"
    assert crosscheck._classify_verdict(36, 38, 37, "Test")[0] == "ALIGNED"
    assert crosscheck._classify_verdict(45, None, 45, "Test")[0] == "UNVERIFIED"

    # 5. Graceful degradation if external feeds fail
    def fail_get(url, headers=None, timeout=8, **_kw):
        raise RuntimeError("network offline")

    monkeypatch.setattr(crosscheck.requests, "get", fail_get)
    r_deg = client.get("/api/sitroom/threat-crosscheck?theater=iran_me&force=true")
    assert r_deg.status_code == 200
    deg_cc = r_deg.json()
    assert set(deg_cc["degraded_sources"]) == {"state_dept", "reliefweb", "gdacs", "cisa_kev"}
    ext_pillar = next(p for p in deg_cc["pillars"] if p["key"] == "external")
    assert ext_pillar["available"] is False


def test_sitroom_market_impact_gates_portfolio_when_alpha_locked(sitroom_client):
    from datetime import datetime, timezone
    from app.apps.sitroom import intel
    from app.core.database import get_connection

    _, client = sitroom_client

    conn = get_connection()
    try:
        _require_stocks_table(conn)
        intel._save_snapshot(
            conn,
            "market_proxies",
            [
                {
                    "symbol": "^VIX",
                    "name": "CBOE Volatility Index",
                    "group": "Risk",
                    "theaters": ["global"],
                    "price": 18.5,
                    "change_pct": 0.02,
                }
            ],
            datetime.now(timezone.utc),
        )
        conn.execute(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, notes, updated_at) VALUES ('XOM', 100, 105.0, '', '2026-12-10T00:00:00Z')"
        )
        conn.commit()
    finally:
        conn.close()

    # Enable Alpha PIN Lock (owner gets unlock cookie)
    r_pin = client.post("/api/alpha-lock/setup", json={"pin": "2468"})
    assert r_pin.status_code == 200

    # Unlocked -> portfolio exposures visible
    r_open = client.get("/api/sitroom/market-impact")
    assert r_open.status_code == 200
    d_open = r_open.json()
    assert d_open["alpha_locked"] is False
    assert any(h["symbol"] == "XOM" for h in d_open["portfolio_exposures"])
    assert d_open["portfolio_total_exposed_value"] > 0
    assert len(d_open["proxies"]) >= 1

    # Family session (no unlock cookie) -> macro proxies still returned, holdings & values stripped
    client.cookies.clear()
    r_locked = client.get("/api/sitroom/market-impact")
    assert r_locked.status_code == 200
    d_locked = r_locked.json()
    assert d_locked["alpha_locked"] is True
    assert d_locked["portfolio_exposures"] == []
    assert d_locked["portfolio_total_exposed_value"] == 0.0
    assert len(d_locked["proxies"]) >= 1


def test_sitroom_watch_rule_allows_custom_theater(sitroom_client):
    _, client = sitroom_client

    r_th = client.post(
        "/api/sitroom/theaters/custom",
        json={
            "theater_id": "custom_arctic",
            "name": "Arctic & High North",
            "short_name": "Arctic",
            "description": "Northern sea routes & subsea cables",
            "center_lat": 71.0,
            "center_lng": 25.0,
            "keywords": ["svalbard", "murmansk", "arctic"],
            "gdelt_query": "svalbard OR murmansk",
        },
    )
    assert r_th.status_code == 200

    r_rule = client.post(
        "/api/sitroom/watches",
        json={"keyword": "Svalbard", "theater": "custom_arctic", "min_severity": "moderate"},
    )
    assert r_rule.status_code == 200
    rule = r_rule.json()
    assert rule["theater"] == "custom_arctic"


def test_sitroom_symbol_exposure_endpoint(sitroom_client):
    _, client = sitroom_client

    r_xom = client.get("/api/sitroom/exposure/XOM")
    assert r_xom.status_code == 200
    xom = r_xom.json()
    assert xom["symbol"] == "XOM"
    assert xom["exposed"] is True
    assert xom["channel"] == "Energy & Hormuz Transit"
    assert len(xom["theaters"]) >= 1
    assert xom["highest_theater"] is not None

    r_none = client.get("/api/sitroom/exposure/AAPL")
    assert r_none.status_code == 200
    assert r_none.json()["exposed"] is False


def test_sitroom_travel_advisory_endpoint(sitroom_client):
    from datetime import datetime, timezone
    from app.apps.sitroom import intel
    from app.core.database import get_connection

    _, client = sitroom_client

    conn = get_connection()
    try:
        intel._save_snapshot(
            conn,
            "crosscheck_external_v1",
            {
                "state_dept": [
                    {
                        "country": "Mexico",
                        "country_lower": "mexico",
                        "level": 3,
                        "title": "Mexico - Level 3: Reconsider Travel",
                        "url": "https://travel.state.gov/mexico",
                        "published_at": "2026-12-10",
                    }
                ],
                "gdacs": [
                    {
                        "title": "Orange Earthquake Alert in Japan",
                        "url": "https://www.gdacs.org/jp",
                        "country": "Japan",
                        "country_lower": "japan",
                        "alert_level": "Orange",
                        "published_at": "2026-12-10",
                    }
                ],
                "reliefweb": [],
                "cisa_kev": {"recent_14d": 0, "ransomware_14d": 0, "total_count": 0, "recent_items": []},
                "degraded_sources": [],
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            datetime.now(timezone.utc),
        )
    finally:
        conn.close()

    r_mex = client.get("/api/sitroom/travel-advisory?destination=Cancun,%20Mexico")
    assert r_mex.status_code == 200
    mex = r_mex.json()
    assert mex["matched"] is True
    assert mex["advisory_level"] == 3
    assert mex["severity"] == "high"
    assert mex["theater_id"] == "americas_latam"

    r_jpn = client.get("/api/sitroom/travel-advisory?destination=Tokyo,%20Japan")
    assert r_jpn.status_code == 200
    jpn = r_jpn.json()
    assert jpn["matched"] is True
    assert jpn["severity"] == "high"
    assert len(jpn["gdacs_alerts"]) == 1
    assert jpn["theater_id"] == "indo_pacific"

    r_none = client.get("/api/sitroom/travel-advisory?destination=NowhereLand")
    assert r_none.status_code == 200
    assert r_none.json()["matched"] is False


def test_sitroom_metis_queries_and_proactive_watch_nudge(sitroom_client):
    from app.core import runtime_scope

    if runtime_scope.is_briefcase_standalone():
        pytest.skip("query_suite_app is full-suite only; standalone Briefcase uses scoped OSINT tools")
    from datetime import datetime, timezone
    from app.apps.sitroom import intel, watches
    from app.core.database import get_connection
    from app.core.metis_agent import compose_executive_briefing, execute_metis_tool, run_metis_proactive_pulse

    _, client = sitroom_client

    now = datetime.now(timezone.utc)
    conn = get_connection()
    try:
        rule = watches.add_watch_rule(conn, "blockade", theater="iran_me", min_severity="high")
        assert rule["keyword"] == "blockade"

        sig_rows = intel.list_rss_feeds(conn)
        sig_list = [f"{r['id']}:{r['url']}:{r['theater']}" for r in sig_rows if r["enabled"]]
        intel._save_snapshot(
            conn,
            "rss_articles",
            {
                "sig": sig_list,
                "articles": [
                    {
                        "id": "art-hormuz-1",
                        "title": "Tanker escorted through Strait of Hormuz amid naval blockade warning",
                        "summary": "Naval standoff escalates near Hormuz chokepoint.",
                        "link": "https://example.org/hormuz",
                        "publisher": "TestWire",
                        "theater": "iran_me",
                        "category": "maritime",
                        "severity": "critical",
                        "location_name": "Strait of Hormuz",
                        "lat": 26.5,
                        "lng": 56.3,
                        "published_at": now.isoformat(),
                    }
                ],
            },
            now,
        )
        intel._save_snapshot(
            conn,
            "crosscheck_external_v1",
            {
                "state_dept": [
                    {
                        "country": "Iran",
                        "country_lower": "iran",
                        "level": 4,
                        "title": "Iran - Level 4: Do Not Travel",
                        "url": "https://travel.state.gov/iran",
                        "published_at": "2026-12-10",
                    }
                ],
                "gdacs": [],
                "reliefweb": [],
                "cisa_kev": {"recent_14d": 1, "ransomware_14d": 0, "total_count": 10, "recent_items": []},
                "degraded_sources": [],
                "updated_at": now.isoformat(),
            },
            now,
        )

        # 1. query_suite_app actions: watches & crosscheck
        cards = {}
        w_res, w_sum = execute_metis_tool(
            conn, "query_suite_app", {"app_id": "sitroom", "action": "watches"}, cards
        )
        assert w_res["total_matches"] >= 1
        assert any(m["keyword"] == "blockade" for m in w_res["matches"])
        assert "Watch Alerts" in w_sum

        cc_res, cc_sum = execute_metis_tool(
            conn, "query_suite_app", {"app_id": "sitroom", "action": "crosscheck"}, cards
        )
        assert "global_check" in cc_res
        assert len(cc_res["theaters"]) >= 1
        assert "Cross-Check" in cc_sum

        # 2. compose_executive_briefing includes 1-line Briefcase context
        brief = compose_executive_briefing(conn, brief_type="morning")
        assert "Briefcase Watch" in brief["body"]

        # 3. run_metis_proactive_pulse creates sitroom_watch nudge outside quiet hours
        pulse = run_metis_proactive_pulse(conn, now_utc=datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc))
        created = pulse.get("nudges") or []
        assert any(n.get("category") == "sitroom_watch" for n in created)
    finally:
        conn.close()


def test_sitroom_domestic_ground_truth_directives_and_chatter_quarantine(sitroom_client, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.apps.sitroom import crosscheck, domestic_intel

    _, client = sitroom_client
    domestic_intel.invalidate_domestic_intel_caches()

    today = datetime.now(timezone.utc)
    today_iso = today.strftime("%Y-%m-%d")
    d_minus_2 = (today - timedelta(days=2)).strftime("%Y-%m-%d")
    d_minus_12 = (today - timedelta(days=12)).strftime("%Y-%m-%d")

    fema_json = {
        "DisasterDeclarationsSummaries": [
            {
                "disasterNumber": "4901",
                "state": "FL",
                "declarationType": "DR",
                "incidentType": "Hurricane",
                "declarationTitle": "Severe Storm Recovery",
                "declarationDate": f"{d_minus_2}T00:00:00.000Z",
                "designatedArea": "Pinellas County",
            },
            {
                "disasterNumber": "3620",
                "state": "CA",
                "declarationType": "EM",
                "incidentType": "Wildfire",
                "declarationTitle": "Emergency Fire Suppression",
                "declarationDate": f"{today_iso}T00:00:00.000Z",
                "designatedArea": "Los Angeles County",
            },
        ]
    }
    ntas_start = (today - timedelta(days=5)).strftime("%Y-%m-%dT00:00:00Z")
    ntas_end = (today + timedelta(days=30)).strftime("%Y-%m-%dT00:00:00Z")
    ntas_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <ntas><alert type="Bulletin" start="{ntas_start}" end="{ntas_end}">
      <title>DHS NTAS Summary of Terrorism Threat</title>
      <summary>Heightened baseline vigilance around public venues; no specific credible plot.</summary>
      <link>https://www.dhs.gov/ntas</link>
    </alert></ntas>"""
    ics_xml = _mock_rss_xml(
        "Siemens SCALANCE Power Grid Controller Advisory",
        "https://www.cisa.gov/ics-advisories/icsa-26-100-01",
        pub_date=today.strftime("%a, %d %b %Y %H:%M:%S GMT"),
    )
    acled_json = {
        "data": [
            {
                "event_id_cnty": "USA1001",
                "event_date": today_iso,
                "sub_event_type": "Peaceful protest",
                "actor1": "Civic Transit Union",
                "admin1": "Illinois",
                "location": "Chicago",
                "latitude": "41.8781",
                "longitude": "-87.6298",
                "fatalities": "0",
                "notes": "Peaceful transit march downtown.",
            },
            {
                "event_id_cnty": "USA1002",
                "event_date": d_minus_2,
                "sub_event_type": "Peaceful protest",
                "actor1": "Students Coalition",
                "admin1": "New York",
                "location": "New York",
                "latitude": "40.7128",
                "longitude": "-74.0060",
                "fatalities": "0",
                "notes": "Rally in lower Manhattan.",
            },
            {
                "event_id_cnty": "USA1003",
                "event_date": d_minus_12,
                "sub_event_type": "Violent demonstration",
                "actor1": "Unnamed Rioters",
                "admin1": "Oregon",
                "location": "Portland",
                "latitude": "45.5152",
                "longitude": "-122.6784",
                "fatalities": "0",
                "notes": "Clashes outside federal building; arrests reported.",
            },
        ]
    }
    reddit_posts = [
        {
            "data": {
                "title": f"Everyone prepping 3-day food supply kit right now? #{i}",
                "permalink": f"/r/PrepperIntel/comments/{i}/prep",
                "created_utc": today.timestamp(),
                "score": 450,
                "num_comments": 120,
            }
        }
        for i in range(12)
    ]
    bsky_posts = {
        "posts": [
            {
                "uri": f"at://did:plc:123/app.bsky.feed.post/{i}",
                "author": {"handle": "observer.bsky.social"},
                "record": {"text": f"Power grid rumor & 72-hour food supply talk #{i}", "createdAt": today.isoformat()},
                "likeCount": 180,
                "repostCount": 60,
                "replyCount": 25,
            }
            for i in range(12)
        ]
    }

    def fake_dom_get(url, params=None, headers=None, timeout=8, stream=False, **_kw):
        resp = MagicMock()
        resp.status_code = 200
        if "fema.gov/api/open" in url:
            resp.json.return_value = fema_json
        elif "dhs.gov/ntas" in url:
            resp.text = ntas_xml
        elif "cisa.gov/cybersecurity-advisories/ics-advisories.xml" in url:
            resp.text = ics_xml
        elif "cisa.gov/cybersecurity-advisories/all.xml" in url:
            resp.text = ics_xml
        elif "dhs.gov/news-releases" in url:
            resp.text = _mock_rss_xml(
                "Ready.gov 72-Hour Family Emergency Plan Update",
                "https://www.ready.gov/kit",
                pub_date=today.strftime("%a, %d %b %Y %H:%M:%S GMT"),
            )
        elif "api.acleddata.com" in url:
            resp.json.return_value = acled_json
        elif "crowd-counting-consortium" in url:
            resp.status_code = 404
            resp.iter_content.return_value = []
        elif "api.gdeltproject.org/api/v2/doc/doc" in url:
            resp.json.return_value = {
                "timeline": [
                    {
                        "data": [
                            {"date": (today - timedelta(days=20)).strftime("%Y%m%dT000000Z"), "value": 4},
                            {"date": (today - timedelta(days=5)).strftime("%Y%m%dT000000Z"), "value": 3},
                            {"date": today.strftime("%Y%m%dT000000Z"), "value": 4},
                        ]
                    }
                ]
            }
        elif "api.gdeltproject.org/api/v2/geo/geo" in url:
            resp.json.return_value = {"type": "FeatureCollection", "features": []}
        elif "news.google.com/rss/search" in url:
            if "site%3Afema.gov" in url or "site:fema.gov" in url or "site:dhs.gov" in url:
                resp.text = _mock_rss_xml(
                    "EU Preparedness Union 72-Hour Household Resilience Strategy",
                    "https://ec.europa.eu/preparedness",
                    pub_date=today.strftime("%a, %d %b %Y %H:%M:%S GMT"),
                )
            else:
                resp.text = _mock_rss_xml(
                    "Government tells citizens to stockpile 3-day food supply in survival kits!",
                    "https://tabloid.example.com/3-day-supply",
                    pub_date=today.strftime("%a, %d %b %Y %H:%M:%S GMT"),
                )
        elif "reddit.com/r/" in url:
            resp.json.return_value = {"data": {"children": reddit_posts[:6]}}
        elif "public.api.bsky.app" in url:
            resp.json.return_value = bsky_posts
        else:
            resp.status_code = 404
            resp.text = ""
            resp.json.return_value = {}
        return resp

    monkeypatch.setattr(domestic_intel.requests, "get", fake_dom_get)

    # 1. ACLED config saves securely and never leaks raw key
    r_cfg_set = client.post(
        "/api/sitroom/domestic/acled-config",
        json={"email": "analyst@example.org", "api_key": "secret-acled-key-999"},
    )
    assert r_cfg_set.status_code == 200
    cfg_set = r_cfg_set.json()
    assert cfg_set["configured"] is True
    assert "secret-acled-key" not in json.dumps(cfg_set)
    r_cfg_get = client.get("/api/sitroom/domestic/acled-config")
    assert r_cfg_get.status_code == 200
    assert r_cfg_get.json()["configured"] is True
    assert "api_key" not in r_cfg_get.json()

    # 2. Domestic overview integrates FEMA, NTAS, CISA ICS, ACLED actors/cities, directives, and chatter quarantine
    r_ov = client.get("/api/sitroom/domestic/overview?window=90d&force=true")
    assert r_ov.status_code == 200, r_ov.text
    ov = r_ov.json()
    gt = ov["ground_truth"]
    assert gt["acled_configured"] is True
    assert gt["peaceful_count"] == 2
    assert gt["violent_count"] == 1
    assert gt["peaceful_pct"] == pytest.approx(66.7, abs=0.2)
    assert gt["fema_summary"]["count_30d"] == 2
    assert gt["ntas_status"]["status"] == "elevated"
    assert gt["cisa_ics_summary"]["grid_energy_14d"] >= 1
    assert any(c["city"] == "Portland" and c["violent"] == 1 for c in gt["top_cities"])
    assert any(a["actor"] == "Civic Transit Union" for a in gt["top_actors"])

    dirs = ov["directives"]
    assert any(d["source_tier"] == "media_echo" and d["is_recycled_guidance"] is True for d in dirs)
    assert any(d["source_tier"] == "primary_agency" for d in dirs)

    chatter = ov["chatter"]
    assert chatter["quarantined"] is True
    assert chatter["chatter_index"] >= 55
    assert any(t["topic"] == "3-Day / 72-Hour Supply" and t["corroborated"] is False for t in chatter["top_chatter_topics"])

    # Verify chatter quarantine verdict: high online chatter vs calm ground truth -> ONLINE_HYPE
    v_code, _, _ = domestic_intel.classify_chatter_reality_verdict(chatter_index=80, ground_truth_index=32)
    assert v_code == "ONLINE_HYPE"

    # 3. 5-Box Dossier works deterministically without Gemini key and caches in SQLite
    r_dos = client.post(
        "/api/sitroom/domestic/directives/analyze",
        json={"title": "Why are governments recommending a 3-day supply of food and water?"},
    )
    assert r_dos.status_code == 200, r_dos.text
    dos = r_dos.json()
    assert dos["model"] == "deterministic-rubric"
    assert "72-hour" in dos["origin_and_provenance"].lower() or "ready.gov" in dos["origin_and_provenance"].lower()
    assert dos["why_now"]
    assert dos["threat_vector_and_actors"]
    assert dos["severity_vs_baseline"]
    assert dos["what_to_expect"]

    r_dos_cached = client.post(
        "/api/sitroom/domestic/directives/analyze",
        json={"title": "Why are governments recommending a 3-day supply of food and water?"},
    )
    assert r_dos_cached.status_code == 200
    assert r_dos_cached.json()["cached"] is True

    # 4. Also verify Gemini JSON path when Gemini key is configured
    monkeypatch.setattr(domestic_intel, "require_gemini_key", lambda _c: "fake-gem-key")
    monkeypatch.setattr(
        domestic_intel,
        "call_gemini_json",
        lambda *_a, **_kw: {
            "tier": "standing_policy",
            "source_tier": "media_echo",
            "origin_and_provenance": "FEMA Ready.gov & EU Preparedness Union doctrine.",
            "why_now": "Routine disaster restoration window (48-72h).",
            "threat_vector_and_actors": "Weather outages & CISA ICS grid resilience.",
            "severity_vs_baseline": "Routine baseline; not an acute alarm.",
            "what_to_expect": "Keep basic 3-day shelf-stable supplies without panic buying.",
            "confidence_note": "Primary-source verified.",
        },
    )
    r_dos_gem = client.post(
        "/api/sitroom/domestic/directives/analyze",
        json={"title": "Custom Gemini Check 72h Directive", "force": True},
    )
    assert r_dos_gem.status_code == 200
    assert "Ready.gov" in r_dos_gem.json()["origin_and_provenance"]

    # 5. us_domestic Threat Cross-Check includes cached OpenFEMA, DHS NTAS & US Unrest Ground Truth
    monkeypatch.setattr(crosscheck.requests, "get", fake_dom_get)
    r_cc = client.get("/api/sitroom/threat-crosscheck?theater=us_domestic&force=true")
    assert r_cc.status_code == 200
    cc_ids = {s["id"] for s in r_cc.json()["external_sources"]}
    assert {"cisa_kev", "openfema", "dhs_ntas", "us_unrest_gt"}.issubset(cc_ids)


def test_domestic_stale_while_revalidate_and_local_safety_watch(sitroom_client, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from unittest.mock import MagicMock

    from app.apps.sitroom import domestic_intel
    from app.core import database

    db_path, client = sitroom_client
    domestic_intel.invalidate_domestic_intel_caches()

    # 1. Seed 45-minute-old snapshots in SQLite with all sources "ok" -> must return instantly with stale_refreshing=True & 0 HTTP calls
    stale_ts = (datetime.now(timezone.utc) - timedelta(minutes=45)).isoformat()
    gt_snap = {
        "ground_truth_index": 24,
        "events_7d": 3,
        "events_30d": 10,
        "baseline_weekly_avg_90d": 2.5,
        "vs_baseline_pct": 20.0,
        "peaceful_count": 3,
        "intervention_count": 0,
        "violent_count": 0,
        "peaceful_pct": 100.0,
        "top_cities": [],
        "top_actors": [],
        "daily_series": [{"date": "2026-12-13", "verified_events": 3, "violent_events": 0, "baseline_avg": 1.0, "chatter_volume": 0}],
        "fema_summary": {"count_30d": 1, "monthly_avg_90d": 1.0, "recent": []},
        "ntas_status": {"status": "quiet", "level": "No Active Alert", "headline": "Quiet", "url": "https://www.dhs.gov", "alerts": []},
        "cisa_ics_summary": {"count_14d": 1, "grid_energy_14d": 0},
        "acled_configured": False,
        "sources_status": {"openfema": "ok", "dhs_ntas": "ok", "cisa_ics": "ok", "ccc": "ok", "gdelt_us": "ok", "acled": "not_configured"},
        "events": [],
        "updated_at": stale_ts,
    }
    ch_snap = {
        "chatter_index": 20,
        "verdict": "CALM_BASELINE",
        "verdict_label": "Calm Baseline",
        "verdict_summary": "Routine.",
        "quarantined": True,
        "top_chatter_topics": [],
        "posts": [],
        "polymarket_markets": [],
        "sources_status": {"reddit": "ok", "bluesky": "ok", "polymarket": "quiet"},
        "updated_at": stale_ts,
    }
    conn = database.get_connection(db_path)
    try:
        conn.execute(
            "INSERT OR REPLACE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
            ("domestic_ground_truth_v1", json.dumps(gt_snap), stale_ts),
        )
        conn.execute(
            "INSERT OR REPLACE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
            ("domestic_directives_v1", json.dumps([]), stale_ts),
        )
        conn.execute(
            "INSERT OR REPLACE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
            ("domestic_chatter_v2", json.dumps(ch_snap), stale_ts),
        )
        conn.commit()
    finally:
        conn.close()

    http_calls = []
    monkeypatch.setattr(domestic_intel.requests, "get", lambda url, *a, **kw: http_calls.append(url))

    r_stale = client.get("/api/sitroom/domestic/overview?window=90d")
    assert r_stale.status_code == 200, r_stale.text
    assert r_stale.json()["stale_refreshing"] is True
    assert r_stale.json()["ground_truth"]["ground_truth_index"] == 24
    assert http_calls == []

    # Verify fresh ground truth load does NOT wrongly mark all-"ok" sources as degraded
    fresh_ts = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
    conn = database.get_connection(db_path)
    try:
        conn.execute(
            "UPDATE sitroom_snapshot_cache SET updated_at = ? WHERE cache_key = 'domestic_ground_truth_v1'",
            (fresh_ts,),
        )
        conn.commit()
        domestic_intel.fetch_us_domestic_ground_truth(conn, force=False)
        assert domestic_intel._GROUND_TRUTH_CACHE["degraded"] is False
    finally:
        conn.close()

    # 2. Local & Campus Breaking Safety Watch: NWS CAP + 24h RSS (filters out sports shooting false positives)
    nws_json = {
        "features": [
            {
                "id": "nws-weather-1",
                "properties": {
                    "@id": "https://api.weather.gov/alerts/w1",
                    "event": "Winter Weather Advisory",
                    "severity": "Minor",
                    "urgency": "Expected",
                    "headline": "Snow showers in Central Indiana",
                    "areaDesc": "Monroe County",
                    "sent": "2026-12-13T16:00:00Z",
                },
            },
            {
                "id": "nws-civil-1",
                "properties": {
                    "@id": "https://api.weather.gov/alerts/c1",
                    "event": "Law Enforcement Warning",
                    "severity": "Severe",
                    "urgency": "Immediate",
                    "headline": "Shelter in place advisory near Bloomington campus",
                    "areaDesc": "Monroe County, IN",
                    "sent": "2026-12-13T18:10:00Z",
                },
            },
        ]
    }
    from email.utils import format_datetime

    _now_rss = datetime.now(timezone.utc)
    _pub_1 = format_datetime(_now_rss - timedelta(hours=2))
    _pub_2 = format_datetime(_now_rss - timedelta(hours=1))
    local_rss_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Google News</title>
      <item>
        <title>Indiana shooting percentage surges past Big Ten rival</title>
        <link>https://example.org/sports-false-pos</link>
        <pubDate>{_pub_1}</pubDate>
        <source>Sports Desk</source>
        <description>Hoosiers shot 54% field-goal shooting in win.</description>
      </item>
      <item>
        <title>Active shooter alert issued at Indiana University Bloomington; shelter in place</title>
        <link>https://indianapublicmedia.org/news/iu-alert-2026</link>
        <pubDate>{_pub_2}</pubDate>
        <source>Indiana Public Media</source>
        <description>IU Notify issued shelter-in-place and lockdown guidance for campus.</description>
      </item>
    </channel></rss>"""

    def fake_local_get(url, *a, **kw):
        resp = MagicMock()
        if "api.weather.gov" in str(url):
            resp.status_code = 200
            resp.json.return_value = nws_json
            resp.text = json.dumps(nws_json)
        elif "news.google.com/rss/search" in str(url):
            resp.status_code = 200
            resp.text = local_rss_xml
        else:
            resp.status_code = 404
            resp.text = ""
        return resp

    monkeypatch.setattr(domestic_intel.requests, "get", fake_local_get)

    r_cfg = client.post(
        "/api/sitroom/domestic/local-watch/config",
        json={
            "state_code": "IN",
            "locations": ["Indiana University", "Bloomington, IN"],
            "authority_links": [
                {"title": "NWS IN Active Alerts", "url": "https://alerts.weather.gov/search?area=IN"},
            ],
        },
    )
    assert r_cfg.status_code == 200, r_cfg.text
    lw = r_cfg.json()
    assert lw["config"]["state_code"] == "IN"
    assert any("emergency.iu.edu" in lk["url"] for lk in lw["authority_links"])
    assert not any("alerts.weather.gov" in lk["url"] for lk in lw["authority_links"])
    assert any("forecast.weather.gov/MapClick.php" in lk["url"] for lk in lw["authority_links"])
    assert lw["nws_alerts"][0]["event"] == "Law Enforcement Warning"
    assert lw["nws_alerts"][0]["category"] == "civil_emergency"
    assert len(lw["breaking_items"]) == 1
    assert lw["breaking_items"][0]["severity"] == "critical"
    assert "Indiana University Bloomington" in lw["breaking_items"][0]["title"]
    assert lw["active_critical_count"] == 2


def test_acled_myacled_config_masking_region_update_and_clear(sitroom_client):
    _, client = sitroom_client
    r_save = client.post(
        "/api/sitroom/domestic/acled-config",
        json={
            "email": "david.osint@example.org",
            "password": "super-secret-acled-pass",
            "regions": ["us_canada", "middle_east"],
            "auto_sync_enabled": False,
        },
    )
    assert r_save.status_code == 200, r_save.text
    cfg = r_save.json()
    assert cfg["configured"] is True
    assert cfg["auth_mode"] == "myacled_web"
    assert cfg["has_password"] is True
    assert cfg["auto_sync_enabled"] is False
    assert cfg["regions"] == ["us_canada", "middle_east"]
    assert "super-secret-acled-pass" not in json.dumps(cfg)

    # Update regions + opt-in auto-sync without re-sending password -> preserves stored password
    r_upd = client.post(
        "/api/sitroom/domestic/acled-config",
        json={
            "regions": ["us_canada", "europe_central_asia"],
            "auto_sync_enabled": True,
        },
    )
    assert r_upd.status_code == 200, r_upd.text
    upd = r_upd.json()
    assert upd["configured"] is True
    assert upd["has_password"] is True
    assert upd["auto_sync_enabled"] is True
    assert upd["regions"] == ["us_canada", "europe_central_asia"]

    r_status = client.get("/api/sitroom/acled/status")
    assert r_status.status_code == 200
    assert r_status.json()["has_password"] is True
    assert "super-secret-acled-pass" not in r_status.text

    # Clear credentials completely
    r_clr = client.post(
        "/api/sitroom/domestic/acled-config",
        json={"email": "", "password": "", "api_key": ""},
    )
    assert r_clr.status_code == 200
    clr = r_clr.json()
    assert clr["configured"] is False
    assert clr["auth_mode"] == "none"
    assert clr["has_password"] is False


def test_acled_csv_xlsx_upload_and_population_max_invariant(sitroom_client, monkeypatch):
    from datetime import datetime, timezone
    import io
    import openpyxl
    from app.apps.sitroom import acled, crosscheck, domestic_intel

    _, client = sitroom_client

    assert acled.map_country_to_theater("Ukraine") == "ukraine"
    assert acled.map_country_to_theater("Iran") == "iran_me"
    assert acled.map_country_to_theater("United States") == "us_domestic"
    assert acled.map_country_to_theater("Taiwan") == "indo_pacific"
    assert acled.map_country_to_theater("Sudan") == "africa_other"
    assert acled.map_country_to_theater("Haiti") == "americas_latam"

    # CSV upload with multiple sub-event rows + multiple weeks for Kyiv & Donbas and US states
    # Verify population_exposure is NEVER summed across sub-events OR weeks (max = 950000, not 2700000)
    csv_body = (
        "WEEK,REGION,COUNTRY,ADMIN1,DISORDER_TYPE,EVENT_TYPE,SUB_EVENT_TYPE,EVENTS,FATALITIES,POPULATION_EXPOSURE,CENTROID_LATITUDE,CENTROID_LONGITUDE\n"
        "2026-12-05,Europe,Ukraine,Kyiv,Political violence,Explosions/Remote violence,Air/drone strike,14,3,950000,50.45,30.52\n"
        "2026-12-05,Europe,Ukraine,Kyiv,Demonstrations,Protests,Peaceful protest,4,0,850000,50.45,30.52\n"
        "2026-11-28,Europe,Ukraine,Kyiv,Political violence,Explosions/Remote violence,Air/drone strike,8,1,900000,50.45,30.52\n"
        "2026-11-28,North America,United States,Indiana,Demonstrations,Protests,Peaceful protest,5,0,210000,39.85,-86.26\n"
        "2026-12-05,North America,United States,Oregon,Political violence,Riots,Violent demonstration,3,1,320000,44.57,-122.07\n"
    ).encode("utf-8")

    r_up_csv = client.post(
        "/api/sitroom/acled/upload",
        data={"dataset_slug": "manual_upload"},
        files={"file": ("acled_weekly_test.csv", csv_body, "text/csv")},
    )
    assert r_up_csv.status_code == 200, r_up_csv.text
    csv_res = r_up_csv.json()
    assert csv_res["imported_rows"] == 5
    assert csv_res["latest_week"] == "2026-12-05"

    # Check map-points aggregation for ukraine: events=26, fatalities=4, max_population_exposure=950000 (NOT summed!)
    r_pts = client.get("/api/sitroom/acled/map-points?theater=ukraine&weeks=4")
    assert r_pts.status_code == 200, r_pts.text
    pts = r_pts.json()
    assert pts["total_events"] == 26
    assert pts["total_fatalities"] == 4
    kyiv = next(p for p in pts["points"] if p["admin1"] == "Kyiv")
    assert kyiv["events"] == 26
    assert kyiv["fatalities"] == 4
    assert kyiv["max_population_exposure"] == 950000

    # Also test XLSX upload for Middle East
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Aggregated"
    ws.append([
        "WEEK", "REGION", "COUNTRY", "ADMIN1", "DISORDER_TYPE", "EVENT_TYPE",
        "SUB_EVENT_TYPE", "EVENTS", "FATALITIES", "POPULATION_BEST",
        "CENTROID_LATITUDE", "CENTROID_LONGITUDE",
    ])
    ws.append(["2026-12-05", "Middle East", "Iran", "Tehran", "Demonstrations", "Protests", "Peaceful protest", 7, 0, 1400000, 35.69, 51.39])
    buf = io.BytesIO()
    wb.save(buf)
    r_up_xlsx = client.post(
        "/api/sitroom/acled/upload",
        data={"dataset_slug": "middle_east"},
        files={"file": ("acled_me.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert r_up_xlsx.status_code == 200, r_up_xlsx.text
    assert r_up_xlsx.json()["imported_rows"] == 1

    r_me_pts = client.get("/api/sitroom/acled/map-points?theater=iran_me&weeks=4")
    assert r_me_pts.status_code == 200
    assert r_me_pts.json()["points"][0]["admin1"] == "Tehran"

    # Threat Cross-Check includes acled_weekly external benchmark offline without hitting live network
    monkeypatch.setattr(crosscheck, "_fetch_state_dept_advisories", lambda: ([], False))
    monkeypatch.setattr(crosscheck, "_fetch_reliefweb_reports", lambda: ([], False))
    monkeypatch.setattr(crosscheck, "_fetch_gdacs_alerts", lambda: ([], False))
    monkeypatch.setattr(crosscheck, "_fetch_cisa_kev", lambda: ({}, False))
    monkeypatch.setattr(
        crosscheck,
        "get_polymarket_payload",
        lambda conn, theater="all", limit=8, force=False: {"markets": [], "movers": [], "degraded": False},
    )
    monkeypatch.setattr(
        crosscheck,
        "get_market_impact",
        lambda conn, force=False: {"proxies": [], "degraded": False},
    )
    monkeypatch.setattr(
        crosscheck,
        "get_theater_summaries",
        lambda conn, force=False: [{"id": "ukraine", "escalation_score": 68, "alert_level": "HIGH", "surge_pct_24h": 15.0}],
    )
    crosscheck.invalidate_crosscheck_caches()
    r_cc = client.get("/api/sitroom/threat-crosscheck?theater=ukraine&force=true")
    assert r_cc.status_code == 200, r_cc.text
    ext_srcs = r_cc.json()["external_sources"]
    assert any(s["id"] == "acled_weekly" and s["available"] is True for s in ext_srcs)

    # Domestic Intel consumes US rows from sitroom_acled_weekly directly with zero external ACLED API calls
    monkeypatch.setattr(domestic_intel, "_fetch_openfema_declarations", lambda now: ({"count_30d": 0, "count_90d": 0, "monthly_avg_90d": 0.0, "recent": []}, [], False))
    monkeypatch.setattr(domestic_intel, "_fetch_dhs_ntas", lambda now: ({"status": "quiet", "active_count": 0, "level": "Quiet", "headline": "None", "url": "https://www.dhs.gov"}, [], False))
    monkeypatch.setattr(domestic_intel, "_fetch_cisa_ics", lambda now: ({"count_14d": 0, "grid_energy_14d": 0, "recent": []}, [], False))
    monkeypatch.setattr(domestic_intel, "_fetch_ccc_csv_events", lambda now: ([], False))
    monkeypatch.setattr(domestic_intel, "_fetch_gdelt_us_unrest", lambda now: ([], [], False))
    monkeypatch.setattr(domestic_intel, "fetch_civil_directives", lambda conn, ground_truth=None, force=False: [])
    monkeypatch.setattr(
        domestic_intel,
        "fetch_us_chatter_vs_reality",
        lambda conn, ground_truth=None, directives=None, force=False: {
            "chatter_index": 20,
            "verdict": "CALM_BASELINE",
            "verdict_label": "Calm Baseline",
            "verdict_summary": "Calm",
            "top_chatter_topics": [],
            "quarantined": True,
            "posts": [],
            "sources_status": {"reddit": "ok", "bluesky": "ok"},
            "updated_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    domestic_intel.invalidate_domestic_intel_caches()
    r_dom = client.get("/api/sitroom/domestic/overview?window=90d&force=true")
    assert r_dom.status_code == 200, r_dom.text
    gt = r_dom.json()["ground_truth"]
    assert gt["sources_status"]["acled"] == "ok"
    assert any(ev["source"] == "ACLED" and ev["city"] == "Oregon" for ev in gt["events"])


def test_acled_myacled_login_html_link_discovery_and_sync(sitroom_client, monkeypatch):
    import requests
    from app.apps.sitroom import acled

    _, client = sitroom_client
    monkeypatch.setattr(acled, "_REGION_REQUEST_DELAY_S", 0.0)

    class FakeSession:
        def __init__(self):
            self.cookies = requests.cookies.RequestsCookieJar()
            self.posted_data = None

        def get(self, url, **kwargs):
            resp = MagicMock()
            resp.url = str(url)
            resp.headers = {}
            if "/user/login" in str(url):
                resp.status_code = 200
                resp.text = (
                    '<html><form id="user-login-form" action="/user/login" method="post">'
                    '<input type="hidden" name="form_build_id" value="build-xyz">'
                    '<input type="hidden" name="form_id" value="user_login_form">'
                    '<input type="email" name="name" value="">'
                    '<input type="password" name="pass" value="">'
                    '<input type="text" name="url" value="">'
                    '<input type="submit" name="op" value="Log in">'
                    "</form></html>"
                )
            elif "aggregated-data-united-states-canada" in str(url):
                # Direct CSV download response
                resp.status_code = 200
                resp.headers = {
                    "Content-Type": "text/csv; charset=utf-8",
                    "Content-Disposition": 'attachment; filename="usa_canada_weekly.csv"',
                }
                resp.content = (
                    b"week,region,country,admin1,disorder_type,event_type,sub_event_type,events,fatalities,population_exposure,centroid_latitude,centroid_longitude\n"
                    b"2026-12-05,North America,United States,Texas,Demonstrations,Protests,Peaceful protest,9,0,540000,31.05,-97.56\n"
                )
                resp.text = resp.content.decode("utf-8")
            elif "aggregated-data-middle-east" in str(url):
                # HTML landing page exposing a /sites/default/files/*.csv link
                resp.status_code = 200
                resp.headers = {"Content-Type": "text/html; charset=utf-8"}
                resp.text = (
                    '<html><body><h1>Middle East Aggregated</h1>'
                    '<a href="/sites/default/files/middle_east_weekly.csv">Download Aggregated CSV</a>'
                    "</body></html>"
                )
            elif "/sites/default/files/middle_east_weekly.csv" in str(url):
                resp.status_code = 200
                resp.headers = {"Content-Type": "text/csv; charset=utf-8"}
                resp.content = (
                    b"week,region,country,admin1,disorder_type,event_type,sub_event_type,events,fatalities,population_exposure,centroid_latitude,centroid_longitude\n"
                    b"2026-12-05,Middle East,Lebanon,South,Political violence,Explosions/Remote violence,Shelling/artillery/missile attack,12,4,310000,33.27,35.20\n"
                )
                resp.text = resp.content.decode("utf-8")
            else:
                resp.status_code = 404
                resp.text = ""
            return resp

        def post(self, url, data=None, **kwargs):
            self.posted_data = data
            self.cookies.set("SSESS1234", "valid-session-token")
            resp = MagicMock()
            resp.status_code = 200
            resp.url = "https://acleddata.com/user/123"
            resp.headers = {"Content-Type": "text/html"}
            resp.text = "<html><body>Welcome to myACLED</body></html>"
            return resp

    fake_sess = FakeSession()
    monkeypatch.setattr(acled.requests, "Session", lambda: fake_sess)

    client.post(
        "/api/sitroom/domestic/acled-config",
        json={
            "email": "analyst@example.org",
            "password": "my-secret-password",
            "regions": ["us_canada", "middle_east"],
        },
    )

    r_sync = client.post("/api/sitroom/acled/sync", json={})
    assert r_sync.status_code == 200, r_sync.text
    sync_data = r_sync.json()
    assert sync_data["status"] == "ok"
    assert sync_data["imported_rows"] == 2
    assert sync_data["latest_week"] == "2026-12-05"
    assert fake_sess.posted_data["form_build_id"] == "build-xyz"
    assert fake_sess.posted_data["url"] == ""

    r_pts = client.get("/api/sitroom/acled/map-points?theater=iran_me&weeks=4")
    assert r_pts.status_code == 200
    assert any(p["country"] == "Lebanon" and p["events"] == 12 for p in r_pts.json()["points"])


def test_acled_antibot_refusal_and_429_cooldown_persistence(sitroom_client, monkeypatch):
    import requests
    from app.apps.sitroom import acled

    _, client = sitroom_client
    monkeypatch.setattr(acled, "_REGION_REQUEST_DELAY_S", 0.0)

    client.post(
        "/api/sitroom/domestic/acled-config",
        json={
            "email": "analyst@example.org",
            "password": "my-secret-password",
            "regions": ["us_canada"],
        },
    )

    # 1. Anti-bot Cloudflare Turnstile detection -> immediately refuses without bypassing
    class TurnstileSession:
        def __init__(self):
            self.cookies = requests.cookies.RequestsCookieJar()

        def get(self, url, **kwargs):
            resp = MagicMock()
            resp.status_code = 403
            resp.url = str(url)
            resp.headers = {"Content-Type": "text/html"}
            resp.text = '<div class="cf-turnstile" data-sitekey="abc"></div>Verify you are human'
            return resp

    monkeypatch.setattr(acled.requests, "Session", lambda: TurnstileSession())
    r_bot = client.post("/api/sitroom/acled/sync", json={})
    assert r_bot.status_code == 200
    assert r_bot.json()["status"] == "anti_bot_blocked"

    # 2. HTTP 429 during sync -> persists cooldown and short-circuits next attempt
    call_counter = {"n": 0}

    class RateLimitedSession:
        def __init__(self):
            self.cookies = requests.cookies.RequestsCookieJar()

        def get(self, url, **kwargs):
            call_counter["n"] += 1
            resp = MagicMock()
            resp.status_code = 429
            resp.url = str(url)
            resp.headers = {"Retry-After": "900"}
            resp.text = "Too Many Requests"
            return resp

    monkeypatch.setattr(acled.requests, "Session", lambda: RateLimitedSession())
    r_429 = client.post("/api/sitroom/acled/sync", json={})
    assert r_429.status_code == 200
    assert r_429.json()["status"] == "rate_limited"
    assert r_429.json()["cooldown_until"] is not None
    assert call_counter["n"] == 1

    # Immediate second call respects persisted SQLite cooldown and does zero HTTP requests
    r_cached_cd = client.post("/api/sitroom/acled/sync", json={})
    assert r_cached_cd.status_code == 200
    assert r_cached_cd.json()["status"] == "rate_limited"
    assert call_counter["n"] == 1


def test_acled_xlsx_bad_dimension_a1_reset():
    import io
    import re
    import zipfile
    import openpyxl
    from app.apps.sitroom import acled

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append([
        "WEEK", "REGION", "COUNTRY", "ADMIN1", "EVENT_TYPE", "SUB_EVENT_TYPE",
        "EVENTS", "FATALITIES", "POPULATION_EXPOSURE", "DISORDER_TYPE",
        "CENTROID_LATITUDE", "CENTROID_LONGITUDE",
    ])
    ws.append([
        "2026-11-28", "North America", "United States", "Indiana", "Protests",
        "Peaceful protest", 6, 0, 250000, "Demonstrations", 39.85, -86.26,
    ])
    orig_buf = io.BytesIO()
    wb.save(orig_buf)

    # Corrupt <dimension ref="..."/> to <dimension ref="A1"/> like R's writexl/openxlsx exports
    patched_buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(orig_buf.getvalue()), "r") as zin, zipfile.ZipFile(
        patched_buf, "w", compression=zipfile.ZIP_DEFLATED
    ) as zout:
        for item in zin.infolist():
            content = zin.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                xml_txt = content.decode("utf-8")
                xml_txt = re.sub(r'<dimension\s+ref="[^"]+"\s*/>', '<dimension ref="A1"/>', xml_txt)
                content = xml_txt.encode("utf-8")
            zout.writestr(item, content)

    rows = acled.parse_acled_aggregated_bytes(
        patched_buf.getvalue(),
        filename="US-and-Canada_aggregated.xlsx",
        dataset_slug="us_canada",
    )
    assert len(rows) == 1
    assert rows[0]["country"] == "United States"
    assert rows[0]["admin1"] == "Indiana"
    assert rows[0]["events"] == 6
    assert rows[0]["population_exposure"] == 250000


def test_sitroom_living_pdb_update_and_local_mode(sitroom_client, monkeypatch):
    from app.apps.sitroom import ai_brief, intel

    def mock_get(url, params=None, headers=None, timeout=10):
        resp = MagicMock()
        resp.status_code = 200
        if "doc/doc" in url:
            resp.json.return_value = {"timeline": [{"data": [{"date": "20261207T000000Z", "value": 30}]}]}
        else:
            resp.text = _mock_rss_xml(
                "Naval escort standoff escalates near Hormuz shipping channel",
                "https://example.com/hormuz-pdb-update",
            )
        return resp

    monkeypatch.setattr(intel.requests, "get", mock_get)
    monkeypatch.setattr(intel.yf, "download", lambda *a, **kw: pd.DataFrame())

    db_file, client = sitroom_client
    conn = database.get_connection(db_file)
    try:
        _require_stocks_table(conn)
        database.save_core_settings(conn, {"gemini_api_key": "fake-key"})
        conn.execute(
            "INSERT INTO stocks (symbol, yahoo_symbol, name, price, sector, industry, is_benchmark, in_watchlist) VALUES ('LMT', 'LMT', 'Lockheed Martin', 510.0, 'Industrials', 'Aerospace & Defense', 0, 1)"
        )
        conn.execute(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, notes, updated_at) VALUES ('LMT', 5, 470.0, '', '2026-12-07T00:00:00Z')"
        )
        conn.commit()
    finally:
        conn.close()

    cloud_calls = {"n": 0}
    local_calls = {"n": 0}

    def fake_cloud_pdb(*a, **kw):
        cloud_calls["n"] += 1
        return {
            "headline": "Morning Baseline: Strait Readiness Elevated",
            "overall_posture": "ELEVATED",
            "executive_summary": "Baseline shipping watch across Hormuz and Red Sea.",
            "theater_bullets": [
                {"theater": "Iran & Middle East", "status": "ELEVATED", "summary": "Patrol density above normal."},
            ],
            "top_escalation_risks": ["Tanker interdiction"],
            "portfolio_action_notes": ["LMT holds defensive hedge value"],
            "watch_next_24h": ["CENTCOM transit advisories"],
            "confidence_note": "Cloud Gemini baseline.",
        }

    def fake_local_update(*a, **kw):
        local_calls["n"] += 1
        if local_calls["n"] == 1:
            return (
                {
                    "headline": "Intraday Escalation: Hormuz Escort Confrontation",
                    "overall_posture": "HIGH",
                    "what_changed": ["Direct escort standoff near Hormuz Strait"],
                    "action_watch": ["Monitor UKMTO maritime alert updates"],
                },
                "local:gemma-4-test",
            )
        return (
            {
                "headline": "Fresh Local Baseline",
                "overall_posture": "GUARDED",
                "executive_summary": "Local Gemma 4 full baseline rebuild.",
                "theater_bullets": [],
                "top_escalation_risks": ["Routine monitoring"],
                "portfolio_action_notes": [],
                "watch_next_24h": ["Overnight radar tracks"],
                "confidence_note": "Local Gemma 4 baseline.",
            },
            "local:gemma-4-test",
        )

    monkeypatch.setattr(ai_brief, "call_gemini_json", fake_cloud_pdb)
    monkeypatch.setattr(ai_brief, "call_local_loaded_json", fake_local_update)

    # Bump iran_me theater score for check-in so deltas_vs_baseline records +8
    orig_get_flashpoints = ai_brief.get_flashpoints_radar
    bump_flag = {"on": False}

    def bumped_flashpoints(c, *, force=False):
        res = orig_get_flashpoints(c, force=force)
        if bump_flag["on"]:
            for a in res.get("alerts") or []:
                if a.get("theater") == "iran_me":
                    a["escalation_score"] = int(a.get("escalation_score") or 0) + 8
        return res

    monkeypatch.setattr(ai_brief, "get_flashpoints_radar", bumped_flashpoints)

    # 1. Morning baseline (Cloud)
    r_base = client.post("/api/sitroom/global-brief")
    assert r_base.status_code == 200, r_base.text
    b0 = r_base.json()
    assert b0["overall_posture"] == "ELEVATED"
    assert b0["current_posture"] == "ELEVATED"
    assert b0["updates"] == []
    assert b0["baseline_snapshot"] is not None
    assert cloud_calls["n"] == 1

    bump_flag["on"] = True

    # 2. Append intraday check-in via Local Gemma 4
    r_upd = client.post("/api/sitroom/global-brief/update?local_only=true")
    assert r_upd.status_code == 200, r_upd.text
    u_data = r_upd.json()
    assert local_calls["n"] == 1
    assert u_data["headline"] == "Morning Baseline: Strait Readiness Elevated"
    assert u_data["overall_posture"] == "ELEVATED"
    assert u_data["current_headline"] == "Intraday Escalation: Hormuz Escort Confrontation"
    assert u_data["current_posture"] == "HIGH"
    assert len(u_data["updates"]) == 1
    upd = u_data["updates"][0]
    assert upd["posture_shifted"] is True
    assert upd["overall_posture"] == "HIGH"
    assert upd["action_watch"] == ["Monitor UKMTO maritime alert updates"]
    assert upd["model"] == "local:gemma-4-test"
    assert upd["deltas_vs_baseline"]["theater_score_deltas"].get("iran_me") == 8

    # 3. Persisted on GET /api/sitroom/global-brief
    r_get = client.get("/api/sitroom/global-brief")
    assert r_get.status_code == 200
    cached_brief = r_get.json()["brief"]
    assert len(cached_brief["updates"]) == 1
    assert cached_brief["current_posture"] == "HIGH"

    # 4. Full rebuild in local_only mode
    r_local_full = client.post("/api/sitroom/global-brief?force=true&local_only=true")
    assert r_local_full.status_code == 200, r_local_full.text
    assert local_calls["n"] == 2
    assert r_local_full.json()["headline"] == "Fresh Local Baseline"
    assert r_local_full.json()["model"] == "local:gemma-4-test"
    assert r_local_full.json()["updates"] == []


def test_sitroom_theater_detail_exposed_holdings_and_alpha_lock(sitroom_client):
    _, client = sitroom_client
    from app.core.database import get_connection

    conn = get_connection()
    try:
        _require_stocks_table(conn)
        conn.execute(
            "INSERT INTO stocks (symbol, yahoo_symbol, name, price, sector, industry, is_benchmark, in_watchlist) VALUES ('TSM', 'TSM', 'TSMC', 190.0, 'Technology', 'Semiconductors', 0, 1)"
        )
        conn.execute(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, notes, updated_at) VALUES ('TSM', 20, 150.0, '', '2026-12-10T00:00:00Z')"
        )
        conn.commit()
    finally:
        conn.close()

    r_pin = client.post("/api/alpha-lock/setup", json={"pin": "2468"})
    assert r_pin.status_code == 200

    # Unlocked -> exposed holdings for indo_pacific includes TSM
    r_open = client.get("/api/sitroom/theaters/indo_pacific")
    assert r_open.status_code == 200, r_open.text
    d_open = r_open.json()
    assert d_open["alpha_locked"] is False
    assert any(h["symbol"] == "TSM" for h in d_open["exposed_holdings"])

    # Locked -> stripped
    client.cookies.clear()
    r_locked = client.get("/api/sitroom/theaters/indo_pacific")
    assert r_locked.status_code == 200
    d_locked = r_locked.json()
    assert d_locked["alpha_locked"] is True
    assert d_locked["exposed_holdings"] == []


def test_sitroom_telemetry_mil_air_parsing_and_ratelimit_persistence(sitroom_client, monkeypatch):
    from app.apps.sitroom import telemetry

    _, client = sitroom_client
    telemetry.invalidate_telemetry_caches()
    calls = {"n": 0}

    def fake_adsb_get(url, headers=None, timeout=10):
        calls["n"] += 1
        resp = MagicMock()
        resp.status_code = 200
        resp.headers = {
            "x-ratelimit-remaining": "3",  # < 8 triggers persisted cooldown
            "x-ratelimit-reset": "600",
        }
        resp.json.return_value = {
            "ac": [
                {
                    "hex": "ae01a1",
                    "flight": "FORTE11 ",
                    "r": "10-2045",
                    "t": "RQ4",
                    "alt_baro": 52000,
                    "gs": 325.4,
                    "true_heading": 115.0,
                    "squawk": "5421",
                    "lat": 44.2,
                    "lon": 31.8,  # ukraine / Black Sea
                },
                {
                    "hex": "ae02b2",
                    "flight": "LAGR220",
                    "r": "62-3540",
                    "t": "K35R",
                    "alt_baro": 28000,
                    "gs": 440.0,
                    "track": 90.0,
                    "lat": 26.8,
                    "lon": 54.0,  # iran_me
                },
                {
                    "hex": "nopos",
                    "flight": "NODATA",
                },
            ]
        }
        return resp

    monkeypatch.setattr(telemetry.requests, "get", fake_adsb_get)

    r1 = client.get("/api/sitroom/telemetry/mil-air?theater=global")
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["total"] == 2
    assert d1["by_theater"]["ukraine"] == 1
    assert d1["by_theater"]["iran_me"] == 1
    assert d1["by_role"]["recon"] == 1
    assert d1["by_role"]["tanker"] == 1
    assert d1["rate_limited"] is True
    assert calls["n"] == 1

    # Theater filter
    r_ukr = client.get("/api/sitroom/telemetry/mil-air?theater=ukraine")
    assert r_ukr.status_code == 200
    assert len(r_ukr.json()["aircraft"]) == 1
    assert r_ukr.json()["aircraft"][0]["callsign"] == "FORTE11"
    assert calls["n"] == 1  # served from cache

    # Forced refresh after memory invalidation still respects SQLite persisted cooldown & skips HTTP
    telemetry.invalidate_telemetry_caches()
    r_cd = client.get("/api/sitroom/telemetry/mil-air?theater=global&force=true")
    assert r_cd.status_code == 200
    assert r_cd.json()["rate_limited"] is True
    assert r_cd.json()["total"] == 2
    assert calls["n"] == 1


def test_sitroom_telemetry_hazards_usgs_eonet_noaa_and_fab_zone(sitroom_client, monkeypatch):
    from app.apps.sitroom import telemetry

    _, client = sitroom_client
    telemetry.invalidate_telemetry_caches()

    def fake_haz_get(url, params=None, headers=None, timeout=10):
        resp = MagicMock()
        resp.status_code = 200
        resp.headers = {}
        if "earthquake.usgs.gov" in url:
            resp.json.return_value = {
                "features": [
                    {
                        "id": "us_hualien",
                        "properties": {
                            "mag": 5.8,
                            "place": "14 km ENE of Hualien, Taiwan",
                            "time": 1797367855000,
                            "tsunami": 0,
                            "url": "https://earthquake.usgs.gov/earthquakes/eventpage/us_hualien",
                        },
                        "geometry": {"coordinates": [121.65, 24.02, 18.4]},
                    },
                    {
                        "id": "us_ak",
                        "properties": {
                            "mag": 4.7,
                            "place": "120 km S of Anchorage, Alaska",
                            "time": 1797360000000,
                            "tsunami": 0,
                            "url": "https://earthquake.usgs.gov/earthquakes/eventpage/us_ak",
                        },
                        "geometry": {"coordinates": [-149.8, 60.1, 35.0]},
                    },
                ]
            }
        elif "eonet.gsfc.nasa.gov" in url:
            resp.json.return_value = {
                "events": [
                    {
                        "id": "EONET_991",
                        "title": "California Canyon Wildfire",
                        "categories": [{"id": "wildfires", "title": "Wildfires"}],
                        "sources": [{"id": "InciWeb", "url": "https://inciweb.wildfire.gov/"}],
                        "geometry": [{"type": "Point", "coordinates": [-118.4, 34.2], "date": "2026-12-15T12:00:00Z"}],
                    }
                ]
            }
        elif "noaa-planetary-k-index" in url:
            resp.json.return_value = [
                {"time_tag": "2026-12-15T15:00:00", "Kp": 6.33},
                {"time_tag": "2026-12-15T18:00:00", "Kp": 5.67},
            ]
        elif "products/alerts.json" in url:
            resp.json.return_value = [
                {
                    "product_id": "K06A",
                    "issue_datetime": "2026-12-15 16:00:00",
                    "message": "Space Weather Message Code: ALTK06\r\nALERT: Geomagnetic K-index of 6\r\nCategory: G2 Moderate",
                }
            ]
        else:
            resp.json.return_value = {}
        return resp

    monkeypatch.setattr(telemetry.requests, "get", fake_haz_get)

    r = client.get("/api/sitroom/telemetry/hazards?theater=global")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["earthquake_count"] == 2
    assert d["eonet_count"] == 1
    assert len(d["fab_zone_alerts"]) == 1
    assert d["fab_zone_alerts"][0]["fab_zone_name"] == "Taiwan Fab Corridor"
    assert d["space_weather"]["storm_scale"] == "G2"
    assert "G2" in d["space_weather"]["storm_label"]
    assert d["space_weather"]["alerts"][0]["product_id"] == "K06A"


def test_sitroom_telemetry_ioda_outages_and_federal_register_directives(sitroom_client, monkeypatch):
    from datetime import datetime, timezone
    from app.apps.sitroom import crosscheck, domestic_intel, telemetry

    _, client = sitroom_client
    telemetry.invalidate_telemetry_caches()
    domestic_intel.invalidate_domestic_intel_caches()

    now_epoch = int(datetime.now(timezone.utc).timestamp())

    def fake_ext_get(url, params=None, headers=None, timeout=10):
        resp = MagicMock()
        resp.status_code = 200
        resp.headers = {}
        if "ioda.inetintel" in url:
            resp.json.return_value = {
                "data": [
                    {
                        "datasource": "bgp",
                        "entity": {"code": "IR", "name": "Iran", "type": "country"},
                        "time": now_epoch - 600,
                        "level": "critical",
                        "condition": "< 0.25",
                        "value": 12.0,
                        "historyValue": 95.0,
                    },
                    {
                        "datasource": "merit-nt",
                        "entity": {"code": "DE", "name": "Germany", "type": "country"},
                        "time": now_epoch - 300,
                        "level": "normal",
                        "condition": "normal",
                    },
                ]
            }
        elif "federalregister.gov" in url:
            if (params or {}).get("conditions[presidential_document_type][]") == "executive_order":
                resp.json.return_value = {
                    "results": [
                        {
                            "document_number": "2026-29001",
                            "title": "Executive Order on Critical Energy Grid Resilience",
                            "type": "Presidential Document",
                            "abstract": "Directs agencies on grid defense.",
                            "html_url": "https://www.federalregister.gov/d/2026-29001",
                            "publication_date": "2026-12-15",
                            "agencies": [{"name": "Executive Office of the President"}],
                        }
                    ]
                }
            else:
                resp.json.return_value = {
                    "results": [
                        {
                            "document_number": "2026-29002",
                            "title": "Notice on Semiconductor Export Control Entity List Update",
                            "type": "Rule",
                            "abstract": "BIS adds entities under Export Administration Regulations.",
                            "html_url": "https://www.federalregister.gov/d/2026-29002",
                            "publication_date": "2026-12-15",
                            "agencies": [{"name": "Industry and Security Bureau"}],
                        }
                    ]
                }
        else:
            resp.status_code = 404
            resp.text = ""
            resp.json.return_value = {}
        return resp

    monkeypatch.setattr(telemetry.requests, "get", fake_ext_get)
    monkeypatch.setattr(crosscheck.requests, "get", fake_ext_get)
    monkeypatch.setattr(domestic_intel.requests, "get", fake_ext_get)

    r_out = client.get("/api/sitroom/telemetry/outages?theater=iran_me")
    assert r_out.status_code == 200, r_out.text
    out_d = r_out.json()
    assert out_d["total_active"] == 1
    assert out_d["alerts"][0]["country_code"] == "IR"
    assert out_d["alerts"][0]["level"] == "critical"

    # CrossCheck reflects IODA outage for iran_me
    r_cc = client.get("/api/sitroom/threat-crosscheck?theater=iran_me")
    assert r_cc.status_code == 200
    ioda_srcs = [s for s in r_cc.json()["external_sources"] if s["id"] == "ioda_outages"]
    assert len(ioda_srcs) == 1
    assert ioda_srcs[0]["available"] is True
    assert "Iran" in ioda_srcs[0]["summary"]

    # Federal Register filings appear via dedicated endpoint AND Domestic Primary Agency Directives
    r_fr = client.get("/api/sitroom/telemetry/federal-register")
    assert r_fr.status_code == 200
    assert r_fr.json()["total"] == 2
    cats = {d["document_number"]: d["category"] for d in r_fr.json()["documents"]}
    assert cats["2026-29001"] == "executive_order"
    assert cats["2026-29002"] == "bis_export_control"

    r_dom = client.get("/api/sitroom/domestic/overview?window=90d")
    assert r_dom.status_code == 200
    dirs = r_dom.json()["directives"]
    assert any(
        d["agency_or_source"] == "BIS (Commerce)"
        and "Semiconductor Export Control" in d["title"]
        and d["source_tier"] == "primary_agency"
        for d in dirs
    )


def test_sitroom_kalshi_merges_with_polymarket_and_filters_sports(sitroom_client, monkeypatch):
    from app.apps.sitroom import polymarket

    _, client = sitroom_client
    polymarket.invalidate_polymarket_cache()

    poly_events = [
        {
            "id": "ev_poly_taiwan",
            "slug": "taiwan-blockade-test",
            "title": "Taiwan naval blockade in 2026?",
            "description": "PLA military blockade",
            "markets": [
                {
                    "id": "pm_tw",
                    "question": "Taiwan blockade?",
                    "outcomes": '["Yes", "No"]',
                    "outcomePrices": '["0.15", "0.85"]',
                    "oneDayPriceChange": 0.03,
                    "volume24hr": 150000.0,
                    "volumeNum": 600000.0,
                    "liquidityNum": 50000.0,
                    "active": True,
                    "closed": False,
                }
            ],
        }
    ]
    kalshi_resp = {
        "events": [
            {
                "event_ticker": "KXTARIFFCHINA-26",
                "title": "US imposes additional tariffs on China semiconductors in 2026?",
                "category": "Economics",
                "markets": [
                    {
                        "ticker": "KXTARIFFCHINA-26-Y",
                        "title": "Will US impose new China chip tariffs?",
                        "yes_sub_title": "By Dec 2026",
                        "last_price_dollars": "0.6200",
                        "previous_price_dollars": "0.5100",
                        "volume_24h_fp": "85000.00",
                        "volume_fp": "210000.00",
                        "open_interest_fp": "44000.00",
                        "close_time": "2026-12-31T00:00:00Z",
                    }
                ],
            },
            {
                "event_ticker": "KXNBA-FINAL",
                "title": "Who wins the NBA finals?",
                "category": "Sports",
                "markets": [
                    {
                        "ticker": "KXNBA-FINAL-BOS",
                        "title": "Boston Celtics win?",
                        "last_price_dollars": "0.3500",
                        "volume_24h_fp": "900000.00",
                        "volume_fp": "2000000.00",
                    }
                ],
            },
        ]
    }

    def fake_pm_get(url, params=None, headers=None, timeout=10):
        resp = MagicMock()
        resp.status_code = 200
        if "kalshi.com" in url:
            resp.json.return_value = kalshi_resp
        else:
            resp.json.return_value = poly_events
        return resp

    monkeypatch.setattr(polymarket.requests, "get", fake_pm_get)

    r = client.get("/api/sitroom/prediction-markets?force=true")
    assert r.status_code == 200, r.text
    mkts = r.json()["markets"]
    assert len(mkts) == 2  # Sports contract filtered out
    by_src = {m["source"]: m for m in mkts}
    assert "Polymarket" in by_src
    assert "Kalshi" in by_src
    k = by_src["Kalshi"]
    assert k["yes_prob"] == pytest.approx(62.0)
    assert k["change_24h_pts"] == pytest.approx(11.0)
    assert k["volume_24h"] == pytest.approx(85000.0)


def test_sitroom_domestic_chatter_lemmy_mastodon_hn_fallback(sitroom_client, monkeypatch):
    from datetime import datetime, timezone
    from app.apps.sitroom import domestic_intel

    _, client = sitroom_client
    domestic_intel.invalidate_domestic_intel_caches()
    now_iso = datetime.now(timezone.utc).isoformat()

    def fake_get(url, params=None, headers=None, timeout=8, **_kw):
        resp = MagicMock()
        resp.status_code = 200
        if "reddit.com" in url or "bsky.app" in url:
            resp.status_code = 403
            resp.text = "Forbidden"
            resp.json.return_value = {}
        elif "lemmy.world" in url:
            resp.json.return_value = {
                "posts": [
                    {
                        "post": {
                            "id": 9001,
                            "name": "National guard deployments discussed ahead of citywide protest",
                            "ap_id": "https://lemmy.world/post/9001",
                            "published": now_iso,
                        },
                        "counts": {"score": 140, "comments": 35},
                        "community": {"name": "news"},
                    }
                ]
            }
        elif "mastodon.social" in url:
            resp.json.return_value = [
                {
                    "id": "masto-77",
                    "language": "en",
                    "created_at": now_iso,
                    "url": "https://mastodon.social/@civic/77",
                    "content": "<p>Unconfirmed power grid substation rumors spreading online tonight</p>",
                    "account": {"acct": "civic@mastodon.social"},
                    "favourites_count": 42,
                    "reblogs_count": 19,
                    "replies_count": 6,
                }
            ]
        elif "hn.algolia.com" in url:
            resp.json.return_value = {
                "hits": [
                    {
                        "objectID": "44110",
                        "title": "CISA warns of critical cyberattack campaign targeting utilities",
                        "url": "https://example.org/cisa-hn",
                        "author": "secanalyst",
                        "points": 210,
                        "num_comments": 55,
                        "created_at": now_iso,
                    }
                ]
            }
        elif "fema.gov/api/open" in url:
            resp.json.return_value = {"DisasterDeclarationsSummaries": []}
        elif "dhs.gov/ntas" in url or "dhs.gov/news-releases" in url or "cisa.gov" in url or "news.google.com" in url:
            resp.text = "<rss><channel></channel></rss>"
        elif "api.acleddata.com" in url or "api.gdeltproject.org" in url:
            resp.json.return_value = {}
        else:
            resp.status_code = 404
            resp.text = ""
            resp.json.return_value = {}
        return resp

    monkeypatch.setattr(domestic_intel.requests, "get", fake_get)

    r = client.get("/api/sitroom/domestic/overview?window=90d")
    assert r.status_code == 200, r.text
    ch = r.json()["chatter"]
    platforms = {p["platform"] for p in ch["posts"]}
    assert {"Lemmy", "Mastodon", "Hacker News"}.issubset(platforms)
    assert ch["sources_status"]["lemmy"] == "ok"
    assert ch["sources_status"]["mastodon"] == "ok"
    assert ch["sources_status"]["hacker_news"] == "ok"
    assert ch["sources_status"]["reddit"] == "degraded"
    assert ch["sources_status"]["bluesky"] == "degraded"
    assert len(ch["top_chatter_topics"]) >= 1


def test_sitroom_reliefweb_rss_parsing_and_kyiv_independent_migration(tmp_path, monkeypatch):
    from app.apps.sitroom import crosscheck, schema

    rss_xml = """<?xml version="1.0" encoding="utf-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>Ukraine Flash Update: Energy Infrastructure Needs</title>
        <link>https://reliefweb.int/report/ukraine/ukraine-flash-update-1</link>
        <pubDate>Tue, 15 Dec 2026 20:00:00 +0000</pubDate>
      </item>
    </channel></rss>"""
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.text = rss_xml
    monkeypatch.setattr(crosscheck.requests, "get", lambda *a, **kw: mock_resp)

    items, deg = crosscheck._fetch_reliefweb_reports()
    assert deg is False
    assert len(items) == 1
    assert "ukraine" in items[0]["countries"]
    assert items[0]["created_at"].startswith("2026-12-15T20:00:00")

    # Legacy DB migration replaces dead kyivindependent.com/feed/ with site:kyivindependent.com RSS
    db_file = tmp_path / "legacy_migrate.db"
    database.init_db(db_file)
    conn = database.get_connection(db_file)
    try:
        conn.execute(
            "UPDATE sitroom_rss_feeds SET url = 'https://kyivindependent.com/feed/' WHERE name = 'Kyiv Independent'"
        )
        conn.execute("DELETE FROM sitroom_snapshot_cache WHERE cache_key = 'meta:feeds_kyiv_ind_v1_migrated'")
        conn.commit()

        schema.init_sitroom_schema(conn)
        row = conn.execute("SELECT url FROM sitroom_rss_feeds WHERE name = 'Kyiv Independent'").fetchone()
        assert row is not None
        assert "site:kyivindependent.com" in row["url"]
    finally:
        conn.close()


def test_sitroom_local_video_summaries_job_and_downstream_wiring(sitroom_client, monkeypatch):
    from datetime import datetime, timezone

    from app.apps.sitroom import ai_brief, intel, polymarket, schema, youtube_feed
    from app.core import agent_toolkits, registry

    db_file, client = sitroom_client

    # 1. Verify sitroom_video_summaries scheduler job metadata
    job_def = next(j for j in registry.list_registered_jobs() if j.id == "sitroom_video_summaries")
    assert job_def.default_enabled is True
    assert job_def.requires_local_llm is True
    assert job_def.lane == "batch_gpu"

    # 2. Deleting a seeded YouTube channel sticks across init_sitroom_schema re-runs
    r_del = client.delete("/api/sitroom/youtube/channels/UCXW9oUSOwt7mcTT5d_5hQcA")
    assert r_del.status_code == 200
    conn = database.get_connection(db_file)
    try:
        schema.init_sitroom_schema(conn)
        ch_rows = conn.execute("SELECT channel_id FROM sitroom_youtube_channels").fetchall()
        assert len(ch_rows) == 13
        assert all(r["channel_id"] != "UCXW9oUSOwt7mcTT5d_5hQcA" for r in ch_rows)

        # 3. Mock Atom feeds + transcripts + local LLM for batch runner
        now_pub = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        def fake_atom_fetch(ch):
            if ch["channel_id"] == "UCT_yBgKSiwb3WP4ACPnF5nA":
                return [
                    {
                        "video_id": "vidNoTx0001",
                        "title": "No captions shipping update",
                        "channel_id": ch["channel_id"],
                        "channel_name": ch["name"],
                        "video_url": "https://www.youtube.com/watch?v=vidNoTx0001",
                        "thumbnail_url": "",
                        "published_at": now_pub,
                        "theater": "red_sea",
                    },
                    {
                        "video_id": "vidHormuz02",
                        "title": "Hormuz Tanker Transit Risk Update",
                        "channel_id": ch["channel_id"],
                        "channel_name": ch["name"],
                        "video_url": "https://www.youtube.com/watch?v=vidHormuz02",
                        "thumbnail_url": "",
                        "published_at": now_pub,
                        "theater": "iran_me",
                    },
                ]
            return []

        monkeypatch.setattr(youtube_feed, "_fetch_channel_atom", fake_atom_fetch)
        monkeypatch.setattr(
            ai_brief,
            "_fetch_video_oembed",
            lambda vid: {"title": f"Title {vid}", "channel_name": "What's Going on With Shipping?"},
        )

        def fake_transcript(vid):
            if vid == "vidNoTx0001":
                raise ValueError("Transcripts are disabled on this video.")
            return "Detailed shipping analysis covering Strait of Hormuz tanker diversions and war risk insurance."

        monkeypatch.setattr(ai_brief, "_fetch_transcript_text", fake_transcript)
        monkeypatch.setattr(ai_brief, "is_interactive_local_llm_busy", lambda: False)

        local_prompts = []

        def fake_local_json(c, prompt, temperature=0.2, timeout=75):
            local_prompts.append(prompt)
            if "Situation Report" in prompt:
                return (
                    {
                        "headline": "Hormuz Tanker Risk Elevated",
                        "threat_level": "HIGH",
                        "escalation_trajectory": "Escalating",
                        "executive_summary": "Tanker premiums rising near Hormuz.",
                        "key_developments": ["AIS dark transits up"],
                        "watchouts_72h": ["Watch naval advisories"],
                        "market_implications": ["CL=F firmer"],
                        "confidence_note": "Synthesized from OSINT & video.",
                    },
                    "gemma4:e4b",
                )
            if "President's Daily Brief" in prompt:
                return (
                    {
                        "headline": "Shipping & Middle East Chokepoints Watch",
                        "overall_posture": "ELEVATED",
                        "executive_summary": "Maritime insurance stress drives energy watch.",
                        "theater_bullets": [],
                        "top_escalation_risks": ["Hormuz transit delay"],
                        "portfolio_action_notes": ["Monitor energy proxies"],
                        "watch_next_24h": ["UKMTO maritime notices"],
                        "confidence_note": "Cached telemetry + local video.",
                    },
                    "gemma4:e4b",
                )
            return (
                {
                    "executive_summary": "Sal explains how Hormuz mine threats lift tanker war-risk rates.",
                    "theaters_covered": ["Iran & Middle East"],
                    "key_takeaways": ["Reroutes add 10-14 transit days"],
                    "escalation_signals": ["Lloyd's war-risk premium spike"],
                    "market_angles": ["Higher Brent & VLCC spot rates"],
                },
                "gemma4:e4b",
            )

        monkeypatch.setattr(ai_brief, "call_local_loaded_json", fake_local_json)

        res = ai_brief.run_local_video_summaries(conn, max_videos=2)
        assert res["analyzed"] == ["vidHormuz02"]
        assert res["skipped_no_transcript"] == ["vidNoTx0001"]
        assert "vidNoTx0001" in ai_brief._load_no_transcript_map(conn)

        # 4. Downstream wiring: SitRep + PDB prompts include cached video summary, and Whisper reads it
        monkeypatch.setattr(
            ai_brief,
            "get_theater_detail",
            lambda c, tid, force=False: {
                "summary": {
                    "theater": tid,
                    "name": "Iran & Middle East",
                    "escalation_score": 68,
                    "alert_level": "HIGH",
                    "surge_pct_24h": 18.0,
                    "avg_tone": -2.1,
                },
                "articles": [],
                "events": [],
            },
        )
        from app.apps.sitroom import telemetry

        monkeypatch.setattr(intel, "get_market_impact", lambda c, force=False: {"proxies": [], "portfolio_exposures": []})
        monkeypatch.setattr(ai_brief, "get_market_impact", lambda c, force=False: {"proxies": [], "portfolio_exposures": []})
        monkeypatch.setattr(ai_brief, "get_polymarket_payload", lambda *a, **kw: {"markets": []})
        monkeypatch.setattr(ai_brief, "get_flashpoints_radar", lambda *a, **kw: {"alerts": [], "theaters": [], "articles": []})
        monkeypatch.setattr(ai_brief, "fetch_osint_news", lambda *a, **kw: ([], None, False))
        monkeypatch.setattr(telemetry, "get_telemetry_pulse", lambda *a, **kw: {})

        ai_brief.generate_theater_sitrep(conn, "iran_me", force=True, local_only=True)
        assert any("Analyst Video Briefings (72h)" in p and "Hormuz" in p for p in local_prompts)

        ctx = ai_brief._collect_global_brief_inputs(conn)
        assert "Hormuz" in ctx["video_briefings_block"]

        cards = {}
        wh_res, wh_msg = agent_toolkits._exec_sitroom_tool(
            conn,
            "get_video_briefing_summaries",
            {"query": "Hormuz"},
            cards,
        )
        assert wh_res["count"] == 1
        assert wh_res["summaries"][0]["video_id"] == "vidHormuz02"
        assert "sitroom-videos" in cards
    finally:
        conn.close()


def test_sitroom_video_summary_transcript_classification_and_scheduler_errors(sitroom_client, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app.apps.sitroom import ai_brief, youtube_feed
    from app.core import scheduler

    db_file, _client = sitroom_client
    conn = database.get_connection(db_file)
    try:
        now_dt = datetime.now(timezone.utc)
        now_pub = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        old_iso = (now_dt - timedelta(hours=25)).isoformat()
        fresh_iso = (now_dt - timedelta(hours=1)).isoformat()

        # Expired (>24h) no-transcript entry should fall off on load
        ai_brief._save_no_transcript_map(
            conn,
            {"vidExpired0": old_iso, "vidFresh000": fresh_iso},
            now_dt.isoformat(),
        )
        loaded = ai_brief._load_no_transcript_map(conn)
        assert "vidExpired0" not in loaded
        assert "vidFresh000" in loaded

        class NoTranscriptFound(Exception):
            pass

        class IpBlocked(Exception):
            pass

        def fake_atom(ch):
            if ch["channel_id"] == "UCT_yBgKSiwb3WP4ACPnF5nA":
                return [
                    {
                        "video_id": "vidNoCap001",
                        "title": "No captions stream",
                        "channel_id": ch["channel_id"],
                        "channel_name": ch["name"],
                        "video_url": "https://www.youtube.com/watch?v=vidNoCap001",
                        "thumbnail_url": "",
                        "published_at": now_pub,
                        "theater": "red_sea",
                    },
                    {
                        "video_id": "vidOk000002",
                        "title": "Red Sea Escalation Brief",
                        "channel_id": ch["channel_id"],
                        "channel_name": ch["name"],
                        "video_url": "https://www.youtube.com/watch?v=vidOk000002",
                        "thumbnail_url": "",
                        "published_at": now_pub,
                        "theater": "red_sea",
                    },
                    {
                        "video_id": "vidRateLim3",
                        "title": "Third Video Blocked 429",
                        "channel_id": ch["channel_id"],
                        "channel_name": ch["name"],
                        "video_url": "https://www.youtube.com/watch?v=vidRateLim3",
                        "thumbnail_url": "",
                        "published_at": now_pub,
                        "theater": "red_sea",
                    },
                    {
                        "video_id": "vidAfter004",
                        "title": "Fourth Video Should Break Early",
                        "channel_id": ch["channel_id"],
                        "channel_name": ch["name"],
                        "video_url": "https://www.youtube.com/watch?v=vidAfter004",
                        "thumbnail_url": "",
                        "published_at": now_pub,
                        "theater": "red_sea",
                    },
                ]
            return []

        monkeypatch.setattr(youtube_feed, "_fetch_channel_atom", fake_atom)
        monkeypatch.setattr(
            ai_brief,
            "_fetch_video_oembed",
            lambda vid: {"title": f"Title {vid}", "channel_name": "Shipping Desk"},
        )
        monkeypatch.setattr(ai_brief, "is_interactive_local_llm_busy", lambda: False)

        seen_vids = []

        def fake_tx(vid):
            seen_vids.append(vid)
            if vid == "vidNoCap001":
                raise NoTranscriptFound("Could not retrieve a transcript for vidNoCap001")
            if vid == "vidRateLim3":
                raise IpBlocked("YouTube is blocking requests (HTTP 429 Too Many Requests)")
            return "Shipping lanes in the Red Sea remain contested."

        monkeypatch.setattr(ai_brief, "_fetch_transcript_text", fake_tx)
        monkeypatch.setattr(
            ai_brief,
            "call_local_loaded_json",
            lambda c, prompt, temperature=0.2, timeout=90: (
                {
                    "executive_summary": "Red Sea diversions persist.",
                    "theaters_covered": ["Sudan / Red Sea"],
                    "key_takeaways": ["Rerouting around Cape"],
                    "escalation_signals": ["Anti-ship launch"],
                    "market_angles": ["Freight rates elevated"],
                },
                "gemma4:e4b",
            ),
        )

        # Case 1 + 2: max_videos=2 -> vidNoCap001 skipped without consuming slot,
        # vidOk000002 analyzed (slot 1), vidRateLim3 errors + breaks before vidAfter004
        res = ai_brief.run_local_video_summaries(conn, max_videos=2)
        assert res["analyzed"] == ["vidOk000002"]
        assert res["skipped_no_transcript"] == ["vidNoCap001"]
        assert len(res["errors"]) == 1
        assert "vidRateLim3" in res["errors"][0]
        assert "vidAfter004" not in seen_vids

        no_tx_after = ai_brief._load_no_transcript_map(conn)
        assert "vidNoCap001" in no_tx_after
        assert "vidRateLim3" not in no_tx_after

        # Case 3: scheduler summary surfaces errors explicitly
        monkeypatch.setattr(
            ai_brief,
            "run_local_video_summaries",
            lambda c, max_videos=2: {
                "analyzed": [],
                "skipped_no_transcript": [],
                "errors": ["vidRateLim3: Transient YouTube transcript error (429)"],
                "remaining": 49,
                "yielded_interactive": False,
            },
        )
        summary = scheduler._execute_job_handler("sitroom_video_summaries", conn, {}, manual=True)
        assert "1 error(s): vidRateLim3: Transient YouTube transcript error (429)" in summary
        assert "49 queued" in summary
    finally:
        conn.close()


def test_get_telemetry_pulse_uses_isolated_connections_for_file_db(sitroom_client, monkeypatch):
    import sqlite3

    from app.apps.sitroom import telemetry
    from app.core import database

    db_file, _client = sitroom_client
    caller_conn = database.get_connection(db_file)
    try:
        seen = []

        def _fake_haz(wconn, theater="global", force=False):
            seen.append(("hazards", id(wconn), wconn is not caller_conn, isinstance(wconn, sqlite3.Connection)))
            return {"hazards": [], "fab_zone_alerts": [], "space_weather": None}

        def _fake_out(wconn, theater="global", force=False):
            seen.append(("outages", id(wconn), wconn is not caller_conn, isinstance(wconn, sqlite3.Connection)))
            return {"alerts": []}

        def _fake_fed(wconn, force=False):
            seen.append(("fedreg", id(wconn), wconn is not caller_conn, isinstance(wconn, sqlite3.Connection)))
            return {"documents": []}

        monkeypatch.setattr(telemetry, "get_physical_hazards", _fake_haz)
        monkeypatch.setattr(telemetry, "get_internet_outages", _fake_out)
        monkeypatch.setattr(telemetry, "get_federal_register_documents", _fake_fed)
        monkeypatch.setattr(telemetry, "get_cached_mil_air", lambda c, theater="global": None)

        res = telemetry.get_telemetry_pulse(caller_conn, theater="global", force=True)
        assert res["hazards"] == []
        assert res["outages"] == []
        assert res["federal_register"] == []
        assert len(seen) == 3
        assert {name for name, _, _, _ in seen} == {"hazards", "outages", "fedreg"}
        assert all(is_distinct and is_sqlite for _, _, is_distinct, is_sqlite in seen)
        # Caller connection remains open and usable afterwards
        assert caller_conn.execute("SELECT 1").fetchone()[0] == 1
    finally:
        caller_conn.close()


def test_gps_jamming_detection_filters_ground_and_mlat():
    from app.apps.sitroom import telemetry

    raw_ac = [
        # Ground tower station with nac_p=0, nic=0 -> MUST be ignored
        {"hex": "aaa001", "flight": "PHXT01", "t": "TWR", "lat": 33.5, "lon": -111.5, "alt_baro": 1200, "nac_p": 0, "nic": 0, "sil": 0, "type": "adsb_icao"},
        # Aircraft on ground -> MUST be ignored
        {"hex": "aaa002", "flight": "GND01", "t": "C17", "lat": 34.0, "lon": 35.5, "alt_baro": "ground", "nac_p": 0, "nic": 0, "sil": 0, "type": "adsb_icao"},
        # MLAT aircraft without real GPS nac_p -> MUST be ignored
        {"hex": "aaa003", "flight": "MLAT1", "t": "K35R", "lat": 34.1, "lon": 35.6, "alt_baro": 28000, "nac_p": 0, "nic": 0, "sil": 0, "type": "mlat"},
        # Two airborne ADS-B aircraft in Eastern Med with severe GPS degradation -> MUST emit high zone
        {"hex": "bbb001", "flight": "RCH101", "t": "C17", "lat": 34.2, "lon": 35.7, "alt_baro": 24000, "nac_p": 2, "nic": 2, "sil": 1, "type": "adsb_icao"},
        {"hex": "bbb002", "flight": "LAGR22", "t": "K35R", "lat": 34.4, "lon": 35.8, "alt_baro": 26000, "nac_p": 3, "nic": 3, "sil": 1, "type": "adsb_icao"},
        # Healthy airborne aircraft in same cell -> counted in total_count, not degraded
        {"hex": "bbb003", "flight": "NATO33", "t": "E3TF", "lat": 34.3, "lon": 35.9, "alt_baro": 30000, "nac_p": 10, "nic": 9, "sil": 3, "type": "adsb_icao"},
    ]
    parsed = telemetry._parse_mil_air_payload(raw_ac, "2026-12-26T17:00:00+00:00")
    assert parsed["gps_degraded_count"] == 2
    assert len(parsed["gps_jamming_zones"]) == 1
    zone = parsed["gps_jamming_zones"][0]
    assert zone["degraded_count"] == 2
    assert zone["total_count"] == 3
    assert zone["severity"] == "high"
    assert set(zone["sample_callsigns"]) == {"RCH101", "LAGR22"}


def test_convergence_alerts_and_welford_baseline_persistence(sitroom_client):
    import json
    from datetime import datetime, timezone

    from app.core import database

    db_file, client = sitroom_client
    conn = database.get_connection(db_file)
    now = datetime.now(timezone.utc).isoformat()
    try:
        # Seed cached RSS (5 high/crit iran_me), Mil-Air (6 airborne incl 2 GPS degraded), and IODA outage (1)
        rss = [
            {"id": f"r{i}", "theater": "iran_me", "severity": "high", "title": f"Alert {i}", "publisher": "BBC"}
            for i in range(5)
        ]
        mil = {
            "aircraft": [
                {"hex": f"h{i}", "theater": "iran_me", "on_ground": False, "gps_degraded": i < 2}
                for i in range(6)
            ],
            "total": 6,
            "updated_at": now,
        }
        outages = {
            "alerts": [{"id": "io1", "theater": "iran_me", "level": "critical", "country_name": "Iran"}],
            "updated_at": now,
        }
        for k, v in (
            ("rss_articles", rss),
            ("telemetry:mil_air", mil),
            ("telemetry:outages", outages),
        ):
            conn.execute(
                "INSERT OR REPLACE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
                (k, json.dumps(v), now),
            )
        conn.commit()
    finally:
        conn.close()

    resp1 = client.get("/api/sitroom/convergence?theater=global")
    assert resp1.status_code == 200
    body1 = resp1.json()
    assert body1["baselines_tracked"] >= 8
    iran_alerts = [a for a in body1["alerts"] if a["theater"] == "iran_me"]
    assert len(iran_alerts) == 1
    assert iran_alerts[0]["stream_count"] >= 3
    assert iran_alerts[0]["level"] in ("HIGH", "CRITICAL")

    # Calling again immediately does NOT increment sample_count beyond 1 (hourly guard)
    resp2 = client.get("/api/sitroom/convergence?theater=iran_me")
    assert resp2.status_code == 200
    conn = database.get_connection(db_file)
    try:
        cnt = conn.execute(
            "SELECT sample_count FROM sitroom_signal_baselines WHERE theater = 'iran_me' AND stream_key = 'mil_air'"
        ).fetchone()["sample_count"]
        assert cnt == 1
    finally:
        conn.close()


def test_convergence_excludes_acled_and_flat_warmed_streams(sitroom_client):
    import json
    from datetime import datetime, timezone

    from app.apps.sitroom import convergence
    from app.core import database

    db_file, _client = sitroom_client
    conn = database.get_connection(db_file)
    now = datetime.now(timezone.utc).isoformat()
    try:
        # Insert heavy ACLED rows + a flat warmed baseline (sample_count=10, m2=0.0, mean=50.0)
        conn.execute(
            """
            INSERT INTO sitroom_acled_weekly (dataset_slug, week, country, admin1, theater, events, fatalities, imported_at)
            VALUES ('latin_america', ?, 'Cuba', 'Havana', 'americas_latam', 500, 10, ?)
            """,
            (datetime.now(timezone.utc).date().isoformat(), now),
        )
        conn.execute(
            """
            INSERT INTO sitroom_signal_baselines (theater, stream_key, sample_count, mean, m2, last_value, last_updated_at)
            VALUES ('americas_latam', 'hazards', 10, 50.0, 0.0, 50.0, ?)
            """,
            (now,),
        )
        conn.execute(
            "INSERT OR REPLACE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
            (
                "telemetry:hazards",
                json.dumps({"hazards": [{"theater": "americas_latam"} for _ in range(50)], "updated_at": now}),
                now,
            ),
        )
        conn.commit()

        assert "acled_events" not in convergence._STREAM_SPECS
        matrix = convergence._collect_cached_stream_values(conn, ["americas_latam"])
        assert "acled_events" not in matrix["americas_latam"]

        res = convergence.compute_convergence_alerts(conn, theater="americas_latam", update_baselines=False)
        assert res["alerts"] == []
    finally:
        conn.close()


def test_cluster_brief_cached_and_map_30d_window(sitroom_client, monkeypatch):
    from app.apps.sitroom import ai_brief

    _db_file, client = sitroom_client
    monkeypatch.setattr(ai_brief, "call_local_loaded_json", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("offline")))
    monkeypatch.setattr(ai_brief, "require_gemini_key", lambda *a, **kw: "")

    payload = {
        "cluster_key": "test-hormuz-01",
        "theater": "iran_me",
        "articles": [
            {"title": "Tankers alter course near Hormuz", "publisher": "BBC", "summary": "Shipping operators reroute."},
            {"title": "Strait of Hormuz sees tanker diversions", "publisher": "gCaptain", "summary": "Vessels hold position."},
        ],
    }
    r1 = client.post("/api/sitroom/news/cluster-brief", json=payload)
    assert r1.status_code == 200
    b1 = r1.json()
    assert b1["corroboration_grade"] == "MODERATE"
    assert b1["source_count"] == 2
    assert b1["cached"] is False

    r2 = client.post("/api/sitroom/news/cluster-brief", json=payload)
    assert r2.status_code == 200
    assert r2.json()["cached"] is True

    # 30d window accepted by /map
    m = client.get("/api/sitroom/map?theater=global&window=30d&force=false")
    assert m.status_code == 200
    assert m.json()["window"] == "30d"


def test_investigation_dossiers_full_lifecycle(sitroom_client, monkeypatch):
    from app.apps.sitroom import dossiers

    _db_file, client = sitroom_client
    monkeypatch.setattr(dossiers, "call_local_loaded_json", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("offline")))
    monkeypatch.setattr(dossiers, "require_gemini_key", lambda *a, **kw: "")

    # Create case
    c_res = client.post(
        "/api/sitroom/cases",
        json={"title": "Hormuz Tanker Risk", "theater": "iran_me", "notes": "Watch freight spreads"},
    )
    assert c_res.status_code == 200
    cid = c_res.json()["id"]

    # Pin item & verify URL dedupe
    item_payload = {
        "item_type": "article",
        "title": "Shipping lane alert issued",
        "url": "https://example.com/hormuz-1",
        "source": "gCaptain",
        "theater": "iran_me",
        "severity": "high",
    }
    p1 = client.post(f"/api/sitroom/cases/{cid}/items", json=item_payload)
    p2 = client.post(f"/api/sitroom/cases/{cid}/items", json=item_payload)
    assert p1.status_code == 200 and p2.status_code == 200
    assert p1.json()["id"] == p2.json()["id"]
    iid = p1.json()["id"]

    # Update analyst note on pinned item
    un = client.patch(f"/api/sitroom/cases/{cid}/items/{iid}", json={"analyst_note": "Confirmed by AIS"})
    assert un.status_code == 200
    assert un.json()["analyst_note"] == "Confirmed by AIS"

    # Synthesize brief (deterministic fallback cached)
    s1 = client.post(f"/api/sitroom/cases/{cid}/synthesize", json={"force": False})
    assert s1.status_code == 200
    assert s1.json()["executive_assessment"]
    assert s1.json()["cached"] is False

    s2 = client.post(f"/api/sitroom/cases/{cid}/synthesize", json={"force": False})
    assert s2.status_code == 200
    assert s2.json()["cached"] is True

    # Get detail shows 1 deduped item and cached brief
    det = client.get(f"/api/sitroom/cases/{cid}")
    assert det.status_code == 200
    assert len(det.json()["items"]) == 1
    assert det.json()["ai_brief"] is not None

    # Delete item then case
    assert client.delete(f"/api/sitroom/cases/{cid}/items/{iid}").status_code == 200
    assert client.delete(f"/api/sitroom/cases/{cid}").status_code == 200
    assert client.get(f"/api/sitroom/cases/{cid}").status_code == 404


def test_sitroom_opml_export_and_import_with_ssrf_guard(sitroom_client):
    _, client = sitroom_client

    # Export OPML returns valid XML with seeded feeds
    r_exp = client.get("/api/sitroom/rss-feeds/opml")
    assert r_exp.status_code == 200, r_exp.text
    assert "application/xml" in r_exp.headers.get("content-type", "")
    assert '<opml version="2.0">' in r_exp.text

    # Reject XXE DOCTYPE declarations
    r_xxe = client.post(
        "/api/sitroom/rss-feeds/import-opml",
        json={"opml_xml": '<!DOCTYPE opml [<!ENTITY xxe "bad">]><opml><body></body></opml>'},
    )
    assert r_xxe.status_code == 400

    # Import valid feed + reject SSRF loopback URL
    sample_opml = """<?xml version="1.0" encoding="UTF-8"?>
    <opml version="2.0">
      <head><title>Test</title></head>
      <body>
        <outline text="ukraine">
          <outline type="rss" text="Example Public Intel" xmlUrl="https://example.org/intel-feed.xml" />
          <outline type="rss" text="Internal SSRF Probe" xmlUrl="http://127.0.0.1:8086/api/health" />
        </outline>
      </body>
    </opml>
    """
    r_imp = client.post("/api/sitroom/rss-feeds/import-opml", json={"opml_xml": sample_opml})
    assert r_imp.status_code == 200, r_imp.text
    d = r_imp.json()
    assert d["added"] == 1
    assert d["rejected"] == 1

    # Re-importing skips duplicate
    r_imp2 = client.post("/api/sitroom/rss-feeds/import-opml", json={"opml_xml": sample_opml})
    assert r_imp2.status_code == 200
    assert r_imp2.json()["added"] == 0
    assert r_imp2.json()["skipped"] == 1


def test_sitroom_classify_and_geocode_v2_precision_and_reactor_stripping():
    from app.apps.sitroom import theaters

    # 1. Caribbean drug-boat strike (formerly mis-tagged indo_pacific / pinned to Taiwan)
    th1, geo1 = theaters.classify_and_geocode_article(
        "2 Killed in Strike on Alleged Drug Boat",
        "U.S. forces with Joint Task Force Western Hemisphere struck a go-fast vessel suspected of drug trafficking on Tuesday, in the fourth strike in a week.",
        default_theater="global",
    )
    assert th1 == "americas_latam"
    assert geo1 is not None
    assert geo1[0] > 0 and geo1[1] < -60  # Western Hemisphere / Caribbean, NOT Taiwan
    assert geo1[3] == "exact"

    # 2. Overseas US strike on Havana must NOT be hijacked by us_domestic / Pentagon
    th2, geo2 = theaters.classify_and_geocode_article(
        "U.S. F-35s Strike Cuban Drone Facilities in Havana, Officials Say",
        "Pentagon officials confirmed the overnight operation.",
        default_theater="global",
    )
    assert th2 == "americas_latam"
    assert geo2 is not None
    assert geo2[2] == "Havana, Cuba"
    assert geo2[3] == "exact"

    # 3. Diplomatic commentator prefix ("Kremlin calls...") must NOT hijack theater to ukraine
    th3, geo3 = theaters.classify_and_geocode_article(
        "Kremlin calls US strike on Cuba 'unprovoked aggression'",
        "Moscow condemned the attack.",
        default_theater="global",
    )
    assert th3 == "americas_latam"
    assert geo3 is not None
    assert geo3[2] == "Cuba"
    assert geo3[3] == "country"

    # 4. Occupied Palestinian Territory -> iran_me (NOT africa_other)
    th4, geo4 = theaters.classify_and_geocode_article(
        "Occupied Palestinian Territory Emergency Response Activity Update",
        "Humanitarian operations continue across the region.",
        default_theater="global",
    )
    assert th4 == "iran_me"
    assert geo4 is not None
    assert geo4[2] == "Palestinian Territories"

    # 5. Un-geocoded feed-default fallback must NOT fabricate a centroid pin
    th5, geo5 = theaters.classify_and_geocode_article(
        "Routine naval budget hearing",
        "Lawmakers reviewed maintenance schedules.",
        default_theater="indo_pacific",
    )
    assert th5 == "indo_pacific"
    assert geo5 is None

    # 6. High-confidence regional match with no specific city -> region_approx
    th6, geo6 = theaters.classify_and_geocode_article(
        "Cartel clashes intensify across South America",
        "Regional security forces increased patrols.",
        default_theater="global",
    )
    assert th6 == "americas_latam"
    assert geo6 is not None
    assert geo6[3] == "region_approx"


def test_sitroom_odds_shock_convergence_quiet_flash_and_rsshub_skip(sitroom_client, monkeypatch):
    from datetime import datetime, timedelta, timezone
    import json
    from app.apps.sitroom import convergence, intel, polymarket
    from app.core import metis_agent, metis_db, metis_telegram
    from app.core.database import get_connection

    now = datetime(2026, 12, 28, 4, 0, tzinfo=timezone.utc)  # 23:00 ET (quiet hours)
    earlier = now - timedelta(minutes=25)
    conn = get_connection()
    try:
        # 1. Rapid odds-shock detector
        markets = [
            {
                "id": "mkt-cuba",
                "title": "US military strike on Cuba this week?",
                "question": "Will the US strike Cuba?",
                "theater": "americas_latam",
                "source": "Polymarket",
                "yes_prob": 42.0,
                "change_24h_pts": 18.0,
                "volume_24h": 45000.0,
                "url": "https://polymarket.com/event/cuba",
            },
            {
                "id": "mkt-thin",
                "title": "Thin strike market",
                "question": "Thin market",
                "theater": "iran_me",
                "source": "Polymarket",
                "yes_prob": 60.0,
                "change_24h_pts": 25.0,
                "volume_24h": 2500.0,  # below $10K
                "url": "https://polymarket.com/event/thin",
            },
            {
                "id": "mkt-drift",
                "title": "Slow drift Iran talks?",
                "question": "Slow drift",
                "theater": "iran_me",
                "source": "Polymarket",
                "yes_prob": 35.0,
                "change_24h_pts": 5.0,
                "volume_24h": 80000.0,
                "url": "https://polymarket.com/event/drift",
            },
            {
                "id": "mkt-sports",
                "title": "Will team win championship?",
                "question": "NBA finals winner",
                "theater": "global",
                "source": "Polymarket",
                "yes_prob": 70.0,
                "change_24h_pts": 30.0,
                "volume_24h": 120000.0,
                "url": "https://polymarket.com/event/sports",
            },
        ]
        conn.execute(
            "INSERT OR REPLACE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
            ("polymarket_markets", json.dumps(markets), now.isoformat()),
        )
        history = [
            {
                "ts": earlier.isoformat(),
                "probs": {
                    "mkt-cuba": 28.0,   # +14 pts in 25m -> SHOULD TRIGGER
                    "mkt-thin": 30.0,   # below $10K -> ignore
                    "mkt-drift": 31.0,  # +4 pts -> ignore
                    "mkt-sports": 40.0, # non-geopolitical -> ignore
                },
            }
        ]
        conn.execute(
            "INSERT OR REPLACE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
            (polymarket.POLYMARKET_HISTORY_KEY, json.dumps(history), earlier.isoformat()),
        )
        conn.commit()

        shocks = polymarket.detect_rapid_odds_shocks(
            conn, min_delta_pts=10.0, min_volume_24h=10000.0, window_minutes=60, now_utc=now
        )
        assert [s["market_id"] for s in shocks] == ["mkt-cuba"]
        assert shocks[0]["delta_pts"] == 14.0
        assert shocks[0]["elapsed_min"] == 25

        # 2. Convergence reads polymarket_markets snapshot key
        matrix = convergence._collect_cached_stream_values(conn, ["americas_latam", "iran_me"])
        assert matrix["americas_latam"]["polymarket_peak"] == 42.0
        assert matrix["iran_me"]["polymarket_peak"] == 60.0

        # 3. Tiered quiet hours helper
        sample_nudges = [
            {"category": "sports_live", "severity": "normal", "title": "Game", "body": "x"},
            {"category": "sitroom_odds_shock", "severity": "high", "title": "Shock", "body": "x"},
            {"category": "sitroom_convergence", "severity": "high", "title": "Conv", "body": "x"},
        ]
        s_list, s_silent = metis_telegram.select_telegram_nudges_with_mode(
            sample_nudges, {"telegram_enabled": True, "quiet_hours_flash_mode": "silent"}, quiet=True
        )
        assert {n["category"] for n in s_list} == {"sitroom_odds_shock", "sitroom_convergence"}
        assert s_silent is True

        a_list, a_silent = metis_telegram.select_telegram_nudges_with_mode(
            sample_nudges, {"telegram_enabled": True, "quiet_hours_flash_mode": "audible"}, quiet=True
        )
        assert len(a_list) == 2 and a_silent is False

        b_list, _ = metis_telegram.select_telegram_nudges_with_mode(
            sample_nudges, {"telegram_enabled": True, "quiet_hours_flash_mode": "block"}, quiet=True
        )
        assert b_list == []

        # 4. Pulse during quiet hours delivers silent flash push for odds shock
        pushed: list[tuple[str, bool]] = []
        monkeypatch.setattr(
            metis_agent,
            "send_telegram_push",
            lambda _c, text, silent=False: pushed.append((text, silent)),
        )
        metis_db.save_metis_config(
            conn,
            {
                "enabled": True,
                "telegram_enabled": True,
                "telegram_bot_token": "tok",
                "telegram_allowed_chat_id": "123",
                "quiet_hours_enabled": True,
                "quiet_hours_start": 22,
                "quiet_hours_end": 7,
                "quiet_hours_flash_mode": "silent",
            },
        )
        pulse = metis_agent.run_metis_proactive_pulse(conn, now_utc=now)
        assert pulse["quiet_hours"] is True
        assert any(n["category"] == "sitroom_odds_shock" for n in pulse["nudges"])
        assert len(pushed) == 1 and pushed[0][1] is True
        assert "Odds Shock" in pushed[0][0]

        # 5. rsshub:// feeds skip cleanly when ATLAS_SCRAPER_URL unset or in testing mode
        items, deg = intel._fetch_single_rss_feed(
            {"id": 999, "name": "Reuters World (RSSHub)", "url": "rsshub://reuters/world", "theater": "global", "category": "wire"}
        )
        assert items == []
        assert deg is False
    finally:
        conn.close()


def test_sitroom_emerging_theaters_filter_overlapping_builtin_regions(sitroom_client, monkeypatch):
    from app.apps.sitroom import ai_brief
    from app.core.database import get_connection

    monkeypatch.setattr(ai_brief, "fetch_osint_news", lambda *a, **kw: ([], [], False))
    monkeypatch.setattr(
        ai_brief,
        "call_local_loaded_json",
        lambda *a, **kw: (
            {
                "clusters": [],
                "watch_triage": [],
                "emerging_theaters": [
                    {
                        "suggested_id": "cuba_tensions",
                        "name": "Cuba Tensions",
                        "short_name": "Cuba",
                        "keywords": ["Cuba", "Havana", "Guantanamo"],
                    },
                    {
                        "suggested_id": "scs_maritime",
                        "name": "South China Sea Maritime Tensions",
                        "short_name": "SCS",
                        "keywords": ["South China Sea", "Spratly"],
                    },
                    {
                        "suggested_id": "arctic_corridor",
                        "name": "Arctic Shipping Corridor",
                        "short_name": "Arctic",
                        "keywords": ["Arctic", "Svalbard", "icebreaker"],
                    },
                ],
            },
            "local:test",
        ),
    )

    conn = get_connection()
    try:
        triage = ai_brief.run_local_osint_triage(conn, force=True)
        names = [e["name"] for e in triage["emerging_theaters"]]
        assert names == ["Arctic Shipping Corridor"]
    finally:
        conn.close()





