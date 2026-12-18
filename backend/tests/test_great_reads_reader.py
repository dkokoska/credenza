from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app import main
from app.core import alpha_lock, database, great_reads, llm as core_llm


class _DummyResponse:
    def __init__(self, text: str, url: str, status_code: int = 200):
        self.text = text
        self.url = url
        self.status_code = status_code
        self.encoding = None

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


@pytest.fixture
def reader_client(tmp_path, monkeypatch):
    core_db = tmp_path / "reader_core.db"
    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.setenv("CREDENZA_TESTING", "1")
    alpha_lock.reset_alpha_lock_runtime_state()
    database.init_db(core_db)

    client = TestClient(main.app)
    try:
        yield core_db, client
    finally:
        alpha_lock.reset_alpha_lock_runtime_state()


def test_format_payload_normalizes_topics_and_returns_articles(reader_client):
    core_db, _ = reader_client
    conn = database.get_connection(core_db)
    try:
        now_dt = datetime.now(timezone.utc)
        today_et = "2026-12-16"
        great_reads._save_cache_record(
            conn,
            {
                "date_et": today_et,
                "fetched_at": now_dt.isoformat(),
                "cursor": 0,
                "articles": [
                    {
                        "id": "a1",
                        "title": "Math & Primes",
                        "deck": "Deck 1",
                        "url": "https://www.quantamagazine.org/primes-1/",
                        "source": "Quanta Magazine",
                        "kicker": "Science & Math",
                        "author": "A. Author",
                        "published_at": "2026-12-16",
                        "image_url": "",
                        "read_minutes": 7,
                    },
                    {
                        "id": "a2",
                        "title": "Rust & Kernels",
                        "deck": "Deck 2",
                        "url": "https://arstechnica.com/kernels-2/",
                        "source": "Ars Technica",
                        "kicker": "Deep Tech",
                        "author": "B. Writer",
                        "published_at": "2026-12-16",
                        "image_url": "",
                        "read_minutes": 6,
                    },
                ],
            },
        )
        payload = great_reads.get_cached_great_reads(conn, today_et=today_et, now_utc=now_dt)
        assert payload["pool_count"] == 2
        assert len(payload["articles"]) == 2
        assert payload["articles"][0]["topic"] == "Science"
        assert payload["articles"][1]["topic"] == "Tech"
        assert payload["featured"]["topic"] == "Science"
    finally:
        conn.close()


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://evil.example.com/essay",
        "http://127.0.0.1:8000/api/health",
        "http://localhost:8000/internal",
        "file:///etc/passwd",
        "https://user:pass@aeon.co/essays/test",
    ],
)
def test_reader_rejects_disallowed_ssrf_urls(reader_client, bad_url):
    _, client = reader_client
    r = client.get("/api/system/daily-briefing/great-reads/reader", params={"url": bad_url})
    assert r.status_code == 400


def test_reader_rejects_redirect_off_allowlist(reader_client, monkeypatch):
    _, client = reader_client

    def fake_get(url, headers=None, timeout=None, allow_redirects=True):
        return _DummyResponse("<html><body><article><p>Blocked redirect target.</p></article></body></html>", "http://169.254.169.254/latest/meta-data/")

    monkeypatch.setattr(great_reads.requests, "get", fake_get)
    r = client.get(
        "/api/system/daily-briefing/great-reads/reader",
        params={"url": "https://www.quantamagazine.org/redirector/"},
    )
    assert r.status_code == 400


def test_reader_extracts_clean_blocks_and_caches(reader_client, monkeypatch):
    _, client = reader_client
    calls = {"n": 0}
    sample_html = """
    <html>
      <head>
        <title>Ignored Title</title>
        <meta property="og:title" content="The Geometry of Prime Gaps" />
        <meta property="og:description" content="New bounds show unexpected structure in random-looking number sequences." />
        <meta property="og:image" content="https://www.quantamagazine.org/wp-content/uploads/primes.jpg" />
        <meta name="author" content="Jordana Cepelewicz" />
      </head>
      <body>
        <nav><p>Menu item should not appear in article body.</p></nav>
        <article>
          <script>window.__evil = true;</script>
          <div class="newsletter"><p>Sign up for our newsletter right now for free!</p></div>
          <p>Mathematicians have studied prime spacing for centuries, yet sudden leaps in prime gap behavior still surprise specialists across analytic number theory.</p>
          <h2>From Sieves to Energy Conservation</h2>
          <p>By adapting dispersive estimates originally built for wave propagation, researchers uncovered tighter constraints on long stretches without primes.</p>
          <blockquote>Even apparent randomness obeys hidden conservation laws when viewed at the right scale.</blockquote>
        </article>
      </body>
    </html>
    """

    def fake_get(url, headers=None, timeout=None, allow_redirects=True):
        calls["n"] += 1
        return _DummyResponse(sample_html, url)

    monkeypatch.setattr(great_reads.requests, "get", fake_get)

    target_url = "https://www.quantamagazine.org/the-geometry-of-prime-gaps-20261216/"
    r1 = client.get("/api/system/daily-briefing/great-reads/reader", params={"url": target_url})
    assert r1.status_code == 200
    d1 = r1.json()
    assert calls["n"] == 1
    assert d1["cached"] is False
    assert d1["title"] == "The Geometry of Prime Gaps"
    assert d1["source"] == "Quanta Magazine"
    assert d1["topic"] == "Science"
    assert d1["author"] == "Jordana Cepelewicz"
    block_texts = [b["text"] for b in d1["blocks"]]
    assert any("Mathematicians have studied prime spacing" in t for t in block_texts)
    assert any(b["type"] == "h2" and b["text"] == "From Sieves to Energy Conservation" for b in d1["blocks"])
    assert any(b["type"] == "blockquote" and "hidden conservation laws" in b["text"] for b in d1["blocks"])
    assert all("Sign up for our newsletter" not in t for t in block_texts)
    assert all("__evil" not in t for t in block_texts)

    # Second read uses SQLite cache with 0 network calls
    r2 = client.get("/api/system/daily-briefing/great-reads/reader", params={"url": target_url})
    assert r2.status_code == 200
    d2 = r2.json()
    assert calls["n"] == 1
    assert d2["cached"] is True
    assert len(d2["blocks"]) == len(d1["blocks"])


def test_tldr_on_demand_and_sqlite_cache(reader_client, monkeypatch):
    _, client = reader_client
    html_body = """
    <html><head><meta property="og:title" content="Archive Clouds" /></head>
    <body><article>
      <p>Nineteenth-century cloud taxonomists combined hand-tinted copperplate engravings with barometer logs to classify high-altitude ice formations.</p>
      <p>Their visual standard allowed ship captains across hemispheres to exchange standardized weather dispatches for the first time.</p>
    </article></body></html>
    """
    monkeypatch.setattr(
        great_reads.requests,
        "get",
        lambda url, headers=None, timeout=None, allow_redirects=True: _DummyResponse(html_body, url),
    )

    llm_calls = {"n": 0}

    def fake_cloud_json(conn, prompt, temperature=0.25, timeout=45):
        llm_calls["n"] += 1
        return (
            {
                "headline_takeaway": "Visual cloud atlases turned erratic skywatching into a shared maritime science.",
                "bullets": [
                    "Standardized copperplate engravings let observers record clouds identically worldwide.",
                    "Ship captains paired taxonomy codes with barometer pressure logs.",
                    "Shared terminology laid the groundwork for synoptic weather mapping.",
                ],
                "why_it_matters": "Common scientific vocabulary unlocks global data collaboration.",
            },
            "gemini-test-model",
        )

    monkeypatch.setattr(core_llm, "call_gemini_cloud_only_json", fake_cloud_json)

    target_url = "https://publicdomainreview.org/essay/archive-clouds/"
    r1 = client.post("/api/system/daily-briefing/great-reads/tldr", json={"url": target_url})
    assert r1.status_code == 200
    t1 = r1.json()
    assert llm_calls["n"] == 1
    assert t1["cached"] is False
    assert len(t1["bullets"]) == 3
    assert t1["model"] == "gemini-test-model"

    # Second call reads from SQLite cache without invoking LLM
    r2 = client.post("/api/system/daily-briefing/great-reads/tldr", json={"url": target_url})
    assert r2.status_code == 200
    t2 = r2.json()
    assert llm_calls["n"] == 1
    assert t2["cached"] is True

    # force=True regenerates cleanly
    r3 = client.post("/api/system/daily-briefing/great-reads/tldr", json={"url": target_url, "force": True})
    assert r3.status_code == 200
    assert llm_calls["n"] == 2


def test_great_reads_bookmarks_read_hide_state_and_new_allowlist(reader_client, monkeypatch):
    core_db, client = reader_client

    # Verify new essay domains are on the Reader allowlist
    for sample_url in (
        "https://www.worksinprogress.news/p/example-essay",
        "https://nautil.us/example-science-essay/",
        "https://www.noemamag.com/example-ideas-essay",
    ):
        assert great_reads._is_allowed_reader_url(sample_url) == sample_url

    now_dt = datetime.now(timezone.utc)
    today_et = great_reads._format_payload.__globals__.get("_ET_TZ")
    from app.core.daily_briefing import _eastern_now

    today_str = _eastern_now(now_dt).strftime("%Y-%m-%d")
    art1 = {
        "id": "wip-1",
        "title": "Why Grid Interconnects Take Five Years",
        "deck": "Permitting queues and transformer bottlenecks.",
        "url": "https://www.worksinprogress.news/p/grid-interconnects",
        "source": "Works in Progress",
        "kicker": "Progress & Design",
        "topic": "Ideas",
        "author": "Ben",
        "published_at": now_dt.isoformat(),
        "image_url": "",
        "read_minutes": 9,
    }
    art2 = {
        "id": "nau-2",
        "title": "The Deep Time of Volcanic Acoustics",
        "deck": "Listening to infrasound across Pacific calderas.",
        "url": "https://nautil.us/volcanic-acoustics/",
        "source": "Nautilus",
        "kicker": "Science & Culture",
        "topic": "Science",
        "author": "Nadia",
        "published_at": now_dt.isoformat(),
        "image_url": "",
        "read_minutes": 7,
    }
    art3 = {
        "id": "noe-3",
        "title": "Planetary Computation Revisited",
        "deck": "How telemetry networks reshaped climate governance.",
        "url": "https://www.noemamag.com/planetary-computation",
        "source": "Noema Magazine",
        "kicker": "Global Ideas",
        "topic": "Ideas",
        "author": "Julian",
        "published_at": now_dt.isoformat(),
        "image_url": "",
        "read_minutes": 10,
    }

    conn = database.get_connection(core_db)
    try:
        great_reads._save_cache_record(
            conn,
            {
                "date_et": today_str,
                "fetched_at": now_dt.isoformat(),
                "cursor": 0,
                "articles": [art1, art2, art3],
            },
        )
    finally:
        conn.close()

    # 1. Bookmark art2 via API
    bm1 = client.post("/api/system/daily-briefing/great-reads/bookmark", json={"article": art2, "saved": True})
    assert bm1.status_code == 200, bm1.text
    d_bm1 = bm1.json()
    assert d_bm1["saved_count"] == 1
    assert d_bm1["saved_articles"][0]["id"] == "nau-2"
    assert any(a["id"] == "nau-2" and a["saved"] is True for a in d_bm1["articles"])

    # 2. Mock HTML fetch on reader load and verify it auto-marks art1 read
    def fake_get(url, headers=None, timeout=None, allow_redirects=True):
        return _DummyResponse(
            "<html><head><title>Grid</title></head><body><article><h1>Grid</h1>"
            "<p>This is a full test article body paragraph about transformer queues and high-voltage substations.</p>"
            "</article></body></html>",
            url,
        )

    monkeypatch.setattr(great_reads.requests, "get", fake_get)
    r_read = client.get("/api/system/daily-briefing/great-reads/reader", params={"url": art1["url"]})
    assert r_read.status_code == 200, r_read.text

    r_after = client.get("/api/system/daily-briefing/great-reads")
    assert r_after.status_code == 200
    d_after = r_after.json()
    assert d_after["read_count"] == 1
    assert any(a["id"] == "wip-1" and a["read"] is True for a in d_after["articles"])

    # 3. Hide art2 -> pool_count shrinks from 3 to 2; unhide restores to 3
    r_hide = client.post(
        "/api/system/daily-briefing/great-reads/state",
        json={"article_id": "nau-2", "action": "hide"},
    )
    assert r_hide.status_code == 200
    assert r_hide.json()["pool_count"] == 2
    assert all(a["id"] != "nau-2" for a in r_hide.json()["articles"])

    r_unhide = client.post(
        "/api/system/daily-briefing/great-reads/state",
        json={"article_id": "nau-2", "action": "unhide"},
    )
    assert r_unhide.status_code == 200
    assert r_unhide.json()["pool_count"] == 3

    # 4. Unbookmark art2 -> saved_count returns to 0
    bm0 = client.post("/api/system/daily-briefing/great-reads/bookmark", json={"article": art2, "saved": False})
    assert bm0.status_code == 200
    assert bm0.json()["saved_count"] == 0
