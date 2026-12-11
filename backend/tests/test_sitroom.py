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


@pytest.fixture
def sitroom_client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_sitroom.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db(db_file)

    from app.apps.sitroom import intel, polymarket, youtube_feed

    empty_pm = MagicMock()
    empty_pm.status_code = 200
    empty_pm.json.return_value = []
    monkeypatch.setattr(polymarket.requests, "get", lambda *a, **kw: empty_pm)

    intel.invalidate_sitroom_intel_caches()
    youtube_feed.invalidate_sitroom_youtube_cache()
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


def _mock_rss_xml(title: str, link: str, pub_date: str = "Mon, 07 Dec 2026 09:00:00 GMT") -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <title>OSINT Wire</title>
        <item>
          <title>{title}</title>
          <link>{link}</link>
          <description>Conflict update regarding {title}</description>
          <pubDate>{pub_date}</pubDate>
        </item>
      </channel>
    </rss>"""


def test_sitroom_schema_seeds_defaults(sitroom_client):
    _, client = sitroom_client

    r_feeds = client.get("/api/sitroom/rss-feeds")
    assert r_feeds.status_code == 200
    feeds = r_feeds.json()
    assert len(feeds) == 24
    assert any("38 North" == f["name"] for f in feeds)
    assert any("Ukrainska Pravda" == f["name"] for f in feeds)
    assert any("Times of Israel" == f["name"] for f in feeds)
    assert any("BBC Latin America" == f["name"] for f in feeds)
    assert any("BBC US & Canada" == f["name"] for f in feeds)

    r_ch = client.get("/api/sitroom/youtube/channels")
    assert r_ch.status_code == 200
    channels = r_ch.json()
    assert len(channels) == 6
    assert any(c["name"] == "Perun" for c in channels)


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
            q = (params or {}).get("query", "")
            val_today = 45 if "Pyongyang" in q else 12
            resp.json.return_value = {
                "timeline": [
                    {
                        "data": [
                            {"date": "20261205T000000Z", "value": 8},
                            {"date": "20261206T000000Z", "value": 9},
                            {"date": "20261207T000000Z", "value": val_today},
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
        lambda conn, prompt, temperature=0.15, timeout=75: (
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

    def _fake_local_json(conn, prompt, temperature=0.2, timeout=75):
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
        lambda conn, prompt, temperature=0.15, timeout=75: (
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
