from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app import main
from app.apps.chef import db as chef_db
from app.core import alpha_lock, database, metis_db, metis_telegram
from app.core.plugins import discover_app_plugins


@pytest.fixture
def briefing_clients(tmp_path, monkeypatch):
    core_db = tmp_path / "briefing_core.db"
    c_db = tmp_path / "briefing_chef.db"

    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.setattr(chef_db, "CHEF_DB_PATH", c_db)
    monkeypatch.setenv("CREDENZA_TESTING", "1")

    alpha_lock.reset_alpha_lock_runtime_state()
    database.init_db(core_db)
    chef_db.init_chef_db(c_db)
    for plugin in discover_app_plugins():
        if plugin.isolate_test_state is not None:
            plugin.isolate_test_state(tmp_path, monkeypatch)

    owner_client = TestClient(main.app)
    family_client = TestClient(main.app)
    try:
        yield core_db, owner_client, family_client
    finally:
        alpha_lock.reset_alpha_lock_runtime_state()


def test_daily_briefing_cross_app_snapshot_alpha_lock_and_telegram(briefing_clients, monkeypatch):
    core_db, owner, family = briefing_clients

    # 1. Seed Chef expiring pantry item + today's meal plan
    today_et = datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
    exp_soon = (datetime.now(ZoneInfo("America/New_York")) + timedelta(days=1)).strftime("%Y-%m-%d")
    r_pan = owner.post(
        "/api/chef/pantry",
        json={"item_name": "Wild Salmon", "location": "Fridge", "expires_on": exp_soon, "amount": 1.0, "unit": "lb"},
    )
    assert r_pan.status_code == 200, r_pan.text
    r_meal = owner.post(
        "/api/chef/meal-plan",
        json={
            "plan_date": today_et,
            "meal_slot": "dinner",
            "custom_title": "Pan-Seared Salmon",
            "prep_reminder_time": "16:30",
            "prep_reminder_text": "Pat dry 30 mins before sear",
        },
    )
    assert r_meal.status_code == 200, r_meal.text

    # 2. Seed Briefcase daily metrics delta, WatchRoom queue, and two nudges (one Alpha-locked, one general)
    conn = database.get_connection(core_db)
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO sitroom_daily_metrics (metric_date, theater, article_count, high_crit_count, escalation_score, updated_at)
            VALUES
              ('2026-12-12', 'ukraine', 12, 3, 60, ?),
              ('2026-12-13', 'ukraine', 18, 5, 74, ?)
            """,
            (now_iso, now_iso),
        )
        conn.commit()
        metis_db.upsert_nudge(
            conn,
            dedup_key="test:morning_brief",
            category="morning_brief",
            severity="info",
            title="Portfolio Morning Brief",
            body="Private portfolio metrics here",
            action_hash="#/portfolio",
        )
        metis_db.upsert_nudge(
            conn,
            dedup_key="test:chef_prep",
            category="chef_prep",
            severity="info",
            title="Dinner Thaw Reminder",
            body="Check salmon in fridge",
            action_hash="#/chef/tonight",
        )
    finally:
        conn.close()

    r_q = owner.post(
        "/api/watchroom/queue",
        json={
            "source": "tmdb",
            "media_type": "movie",
            "external_id": "test-999",
            "title": "Arrival",
            "status": "watching",
            "year": "2016",
        },
    )
    assert r_q.status_code == 200, r_q.text

    # 4. Unlocked fetch shows full cross-app data + Alpha + both nudges
    r_open = owner.get("/api/system/daily-briefing")
    assert r_open.status_code == 200, r_open.text
    open_data = r_open.json()
    assert open_data["alpha"]["locked"] is False
    assert "portfolio" in open_data["alpha"]
    assert any(m["title"] == "Pan-Seared Salmon" for m in open_data["chef"]["today_meals"])
    assert any(p["name"] == "Wild Salmon" for p in open_data["chef"]["expiring_pantry"])
    assert any(td["theater"] == "ukraine" and td["delta"] == 14 for td in open_data["briefcase"]["theater_deltas"])
    assert any(q["title"] == "Arrival" for q in open_data["watchroom"]["queue_items"])
    assert any(n["category"] == "morning_brief" for n in open_data["suite"]["nudges"])

    # 5. Enable Alpha PIN Lock -> unlocked owner still sees Alpha; locked family session does NOT!
    r_pin = owner.post("/api/alpha-lock/setup", json={"pin": "2580"})
    assert r_pin.status_code == 200, r_pin.text

    r_locked = family.get("/api/system/daily-briefing")
    assert r_locked.status_code == 200, r_locked.text
    locked_data = r_locked.json()
    assert locked_data["meta"]["alpha_locked"] is True
    assert locked_data["alpha"]["locked"] is True
    assert "portfolio" not in locked_data["alpha"]
    assert "prebuy" not in locked_data["alpha"]
    assert not any(n["category"] == "morning_brief" for n in locked_data["suite"]["nudges"])
    assert any(n["category"] == "chef_prep" for n in locked_data["suite"]["nudges"])

    # 6. Telegram push endpoint: graceful skip when unconfigured, success when mocked
    r_tg_skip = family.post("/api/system/daily-briefing/telegram?live_sports=false")
    assert r_tg_skip.status_code == 200
    tg_skip = r_tg_skip.json()
    assert tg_skip["ok"] is False
    assert "PIN-locked" in tg_skip["preview"]
    assert "Pan-Seared Salmon" in tg_skip["preview"]

    pushed = []
    monkeypatch.setattr(
        metis_telegram,
        "send_telegram_push",
        lambda c, text, **kw: pushed.append(text) or {"ok": True, "sent_chunks": 1},
    )
    r_tg_ok = owner.post("/api/system/daily-briefing/telegram?live_sports=false")
    assert r_tg_ok.status_code == 200
    assert r_tg_ok.json()["ok"] is True
    assert r_tg_ok.json()["sent_chunks"] == 1
    assert len(pushed) == 1


def test_daily_briefing_editors_note_caching_and_alpha_lock_isolation(briefing_clients, monkeypatch):
    from app.core import llm as core_llm

    core_db, owner, family = briefing_clients

    calls = []

    def fake_cloud_json(conn, prompt, temperature=0.25, timeout=45, **kw):
        calls.append(prompt)
        idx = len(calls)
        locked_prompt = "PIN-LOCKED" in prompt
        return (
            {
                "headline": f"Broadsheet Dispatch #{idx}" + (" (Public Edition)" if locked_prompt else " (Full)"),
                "deck": "Markets steady while kitchen and vault items demand evening attention.",
                "body": "Paragraph one covers top macro and intelligence dispatches.\n\nParagraph two highlights tonight's dinner prep and collector harvest stats.",
                "bullets": [
                    "Check theater metrics in Briefcase",
                    "Use expiring fridge staples tonight",
                ],
            },
            "gemini-3.5-flash-lite",
        )

    monkeypatch.setattr(core_llm, "call_gemini_cloud_only_json", fake_cloud_json)

    # First POST generates & caches unlocked note
    r1 = owner.post("/api/system/daily-briefing/editors-note?live_sports=false&provider=cloud")
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["cached"] is False
    assert d1["alpha_locked"] is False
    assert d1["headline"] == "Broadsheet Dispatch #1 (Full)"
    assert len(d1["bullets"]) == 2
    assert len(calls) == 1

    # Second POST hits today's cache without re-invoking LLM
    r2 = owner.post("/api/system/daily-briefing/editors-note?live_sports=false&provider=cloud")
    assert r2.status_code == 200, r2.text
    d2 = r2.json()
    assert d2["cached"] is True
    assert d2["headline"] == "Broadsheet Dispatch #1 (Full)"
    assert len(calls) == 1

    # GET /api/system/daily-briefing includes the cached editorial note for unlocked session
    r_get_open = owner.get("/api/system/daily-briefing")
    assert r_get_open.status_code == 200
    assert r_get_open.json()["editorial"]["headline"] == "Broadsheet Dispatch #1 (Full)"

    # force=true regenerates
    r_force = owner.post("/api/system/daily-briefing/editors-note?force=true&live_sports=false&provider=cloud")
    assert r_force.status_code == 200
    assert r_force.json()["cached"] is False
    assert r_force.json()["headline"] == "Broadsheet Dispatch #2 (Full)"
    assert len(calls) == 2

    # Enable Alpha Lock: locked family client must NOT receive unlocked editorial note
    r_pin = owner.post("/api/alpha-lock/setup", json={"pin": "2580"})
    assert r_pin.status_code == 200

    r_get_locked = family.get("/api/system/daily-briefing")
    assert r_get_locked.status_code == 200
    assert r_get_locked.json()["meta"]["alpha_locked"] is True
    assert r_get_locked.json()["editorial"] is None

    # Locked session generates its own redacted Editor's Note and caches separately
    r_locked_gen = family.post("/api/system/daily-briefing/editors-note?live_sports=false&provider=cloud")
    assert r_locked_gen.status_code == 200, r_locked_gen.text
    d_locked = r_locked_gen.json()
    assert d_locked["cached"] is False
    assert d_locked["alpha_locked"] is True
    assert "(Public Edition)" in d_locked["headline"]
    assert "PIN-LOCKED" in calls[-1]
    assert len(calls) == 3

    # Unlocked owner still sees its own unredacted cached editorial note
    r_owner_after = owner.get("/api/system/daily-briefing")
    assert r_owner_after.status_code == 200
    assert r_owner_after.json()["editorial"]["headline"] == "Broadsheet Dispatch #2 (Full)"


def test_daily_briefing_photos_games_and_spoken_audio_with_alpha_lock(briefing_clients, tmp_path, monkeypatch):
    from app.apps.games import db as games_db
    from app.apps.photos import db as photos_db
    from app.core import daily_briefing, llm as core_llm

    _, owner, family = briefing_clients
    daily_briefing._BRIEFING_AUDIO_CACHE.clear()

    # 1. Seed temporary Darkroom photos.db with an "On This Day" photo from 2 years ago
    photos_root = tmp_path / "photos_root"
    photos_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(photos_db, "PHOTOS_ROOT_OVERRIDE", photos_root)
    monkeypatch.setattr(photos_db, "_PHOTOS_INITIALIZED_PATHS", set())
    photos_db.init_photos_db(photos_root)

    now_et = daily_briefing._eastern_now()
    two_yrs_ago = f"{now_et.year - 2}-{now_et.strftime('%m-%d')}"
    pconn = photos_db.get_photos_connection(photos_root)
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        pconn.execute(
            """
            INSERT INTO photos (
                rel_path, filename, ext, media_type, folder_rel, sha256,
                captured_at, captured_date, year_month, month_day, location_label,
                rating, favorite, ai_caption, thumb_version, created_at, updated_at
            )
            VALUES (?, ?, ?, 'photo', '', ?, ?, ?, ?, ?, ?, 5, 1, ?, 2, ?, ?)
            """,
            (
                "2024/golden_hour.jpg",
                "golden_hour.jpg",
                ".jpg",
                "abc123",
                f"{two_yrs_ago}T17:30:00",
                two_yrs_ago,
                two_yrs_ago[:7],
                now_et.strftime("%m-%d"),
                "Pittsburgh, PA",
                "Sunset over the Three Rivers bridges",
                now_iso,
                now_iso,
            ),
        )
        pconn.commit()
    finally:
        pconn.close()

    # 2. Seed temporary Parlor games.db with today + yesterday completed games for 2-day streak
    g_db_path = tmp_path / "test_games.db"
    monkeypatch.setattr(games_db, "GAMES_DB_PATH", g_db_path)
    monkeypatch.setattr(games_db, "_GAMES_INITIALIZED_PATHS", set())
    games_db.init_games_db(g_db_path)
    gconn = games_db.get_games_connection(g_db_path)
    try:
        today_utc = now_et.replace(hour=10, minute=0, second=0, microsecond=0).astimezone(timezone.utc).isoformat()
        yesterday_utc = (now_et - timedelta(days=1)).replace(hour=20, minute=0, second=0, microsecond=0).astimezone(timezone.utc).isoformat()
        gconn.execute(
            """
            INSERT INTO game_history (room_code, game_type, mode, title, difficulty, outcome, winner_name, scores_json, duration_seconds, completed_at)
            VALUES
              ('R1', 'connections', 'solo', 'Daily Connections', 'medium', 'won', 'David', '{}', 90, ?),
              ('R2', 'wordle', 'solo', 'Daily Wordle', 'medium', 'won', 'David', '{}', 45, ?)
            """,
            (yesterday_utc, today_utc),
        )
        gconn.commit()
    finally:
        gconn.close()

    # 3. Verify GET /api/system/daily-briefing includes photos + games
    r_open = owner.get("/api/system/daily-briefing")
    assert r_open.status_code == 200, r_open.text
    snap = r_open.json()
    assert snap["photos"]["enabled"] is True
    assert snap["photos"]["total_photos"] == 1
    assert snap["photos"]["featured"]["mode"] == "on_this_day"
    assert snap["photos"]["featured"]["years_ago"] == 2
    assert snap["photos"]["featured"]["thumb_url"].startswith("/api/photos/items/")
    assert snap["games"]["enabled"] is True
    assert snap["games"]["daily_streak"] == 2
    assert snap["games"]["played_today"] == ["wordle"]
    assert any(p["id"] == "wordle" and p["played_today"] is True for p in snap["games"]["daily_puzzles"])

    # 4. Spoken script & TTS audio caching with Alpha Lock isolation
    r_script_open = owner.get("/api/system/daily-briefing/spoken-script?live_sports=false")
    assert r_script_open.status_code == 200, r_script_open.text
    assert r_script_open.json()["alpha_locked"] is False
    assert "daily puzzle streak is 2 days" in r_script_open.json()["script"]

    tts_calls = []

    def fake_tts(conn, text, voice="Charon", style="", model="gemini-3.8-flash-tts", timeout=60):
        tts_calls.append({"voice": voice, "text": text})
        dummy_wav = b"RIFF\x24\x00\x00\x00WAVEfmt " + voice.encode("ascii") + f"-{len(tts_calls)}".encode("ascii")
        return dummy_wav, "gemini-3.8-flash-tts"

    monkeypatch.setattr(core_llm, "call_gemini_tts_wav", fake_tts)

    a1 = owner.post("/api/system/daily-briefing/audio?voice=Charon&live_sports=false")
    assert a1.status_code == 200, a1.text
    assert a1.headers["content-type"].startswith("audio/wav")
    assert a1.headers["x-audio-cached"] == "false"
    assert a1.headers["x-audio-voice"] == "Charon"
    assert len(tts_calls) == 1

    a2 = owner.post("/api/system/daily-briefing/audio?voice=Charon&live_sports=false")
    assert a2.status_code == 200
    assert a2.headers["x-audio-cached"] == "true"
    assert a2.content == a1.content
    assert len(tts_calls) == 1

    # Alpha Lock: locked session must NOT hit unlocked WAV cache and must omit Alpha metrics
    r_pin = owner.post("/api/alpha-lock/setup", json={"pin": "2580"})
    assert r_pin.status_code == 200

    r_script_locked = family.get("/api/system/daily-briefing/spoken-script?live_sports=false")
    assert r_script_locked.status_code == 200
    assert r_script_locked.json()["alpha_locked"] is True
    assert "locked for privacy" in r_script_locked.json()["script"]

    a_locked = family.post("/api/system/daily-briefing/audio?voice=Charon&live_sports=false")
    assert a_locked.status_code == 200
    assert a_locked.headers["x-audio-cached"] == "false"
    assert a_locked.content != a1.content
    assert "locked for privacy" in tts_calls[-1]["text"]
    assert len(tts_calls) == 2

    daily_briefing._BRIEFING_AUDIO_CACHE.clear()


def test_daily_briefing_photo_quality_filter_and_skip_reject_actions(briefing_clients, tmp_path, monkeypatch):
    from app.apps.photos import db as photos_db
    from app.core import daily_briefing

    _, owner, _ = briefing_clients

    photos_root = tmp_path / "photos_quality_root"
    photos_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(photos_db, "PHOTOS_ROOT_OVERRIDE", photos_root)
    monkeypatch.setattr(photos_db, "_PHOTOS_INITIALIZED_PATHS", set())
    photos_db.init_photos_db(photos_root)

    now_et = daily_briefing._eastern_now()
    two_yrs_ago = f"{now_et.year - 2}-{now_et.strftime('%m-%d')}"
    one_yr_ago = f"{now_et.year - 1}-{now_et.strftime('%m-%d')}"
    today_md = now_et.strftime("%m-%d")
    now_iso = datetime.now(timezone.utc).isoformat()

    pconn = photos_db.get_photos_connection(photos_root)
    try:
        rows = [
            # 1. Permanently rejected photo (even with high rating) -> never picked
            ("2025/rejected.jpg", "rejected.jpg", ".jpg", "sha1", f"{one_yr_ago}T10:00:00", one_yr_ago, one_yr_ago[:7], today_md,
             "Canon", "EOS R5", 4000, 3000, 500.0, 5, "reject", 1, "", '["#abcdef"]', "Family trip", now_iso, now_iso),
            # 2. Screenshot PNG without camera EXIF -> rejected
            ("2025/Screenshot_2025.png", "Screenshot_2025.png", ".png", "sha2", f"{one_yr_ago}T11:00:00", one_yr_ago, one_yr_ago[:7], today_md,
             "", "", 1179, 2556, 300.0, 0, "unflagged", 0, "", '["#ffffff"]', "", now_iso, now_iso),
            # 3. Blurry dark pocket shot -> rejected
            ("2025/pocket.jpg", "pocket.jpg", ".jpg", "sha3", f"{one_yr_ago}T12:00:00", one_yr_ago, one_yr_ago[:7], today_md,
             "Apple", "iPhone 15", 4032, 3024, 12.0, 0, "unflagged", 0, "", '["#040404", "#0a0a0a"]', "", now_iso, now_iso),
            # 4. Receipt / OCR-heavy document -> rejected
            ("2025/receipt.jpg", "receipt.jpg", ".jpg", "sha4", f"{one_yr_ago}T13:00:00", one_yr_ago, one_yr_ago[:7], today_md,
             "Apple", "iPhone 15", 3024, 4032, 420.0, 0, "unflagged", 0,
             "TOTAL DUE $48.29 SUBTOTAL $45.00 TAX $3.29 STORE RECEIPT THANK YOU FOR SHOPPING WITH US TODAY",
             '["#f5f5f5"]', "Grocery receipt", now_iso, now_iso),
            # 5. Clean plain real camera photo
            ("2024/lake.jpg", "lake.jpg", ".jpg", "sha5", f"{two_yrs_ago}T14:00:00", two_yrs_ago, two_yrs_ago[:7], today_md,
             "Apple", "iPhone 15 Pro", 4032, 3024, 320.0, 0, "unflagged", 0, "", '["#2266aa", "#88bbdd"]',
             "Calm morning at the lake", now_iso, now_iso),
            # 6. Clean portrait with detected face -> should outrank #5
            ("2024/portrait.jpg", "portrait.jpg", ".jpg", "sha6", f"{two_yrs_ago}T15:00:00", two_yrs_ago, two_yrs_ago[:7], today_md,
             "Sony", "ILCE-7M4", 4000, 3000, 410.0, 0, "unflagged", 0, "", '["#d8a070", "#335577"]',
             "Smiling family portrait outdoors", now_iso, now_iso),
        ]
        for row in rows:
            pconn.execute(
                """
                INSERT INTO photos (
                    rel_path, filename, ext, media_type, folder_rel, sha256,
                    captured_at, captured_date, year_month, month_day,
                    camera_make, camera_model, width, height, sharpness,
                    rating, flag, favorite, ocr_text, palette_json, ai_caption,
                    thumb_version, created_at, updated_at
                )
                VALUES (?, ?, ?, 'photo', '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                row,
            )
        portrait_id = int(pconn.execute("SELECT id FROM photos WHERE filename = 'portrait.jpg'").fetchone()["id"])
        lake_id = int(pconn.execute("SELECT id FROM photos WHERE filename = 'lake.jpg'").fetchone()["id"])
        pconn.execute(
            "INSERT INTO photo_faces (photo_id, bbox_json, confidence, created_at) VALUES (?, '[10,10,50,50]', 0.99, ?)",
            (portrait_id, now_iso),
        )
        pconn.commit()
    finally:
        pconn.close()

    # Companion Dock Frame clean_showcase=true filters out all 4 duds, returning only clean shots
    r_clean = owner.get("/api/photos/items", params={"clean_showcase": "true"})
    assert r_clean.status_code == 200, r_clean.text
    clean_names = [it["filename"] for it in r_clean.json()["items"]]
    assert sorted(clean_names) == ["lake.jpg", "portrait.jpg"]
    assert r_clean.json()["total"] == 2

    # Normal Darkroom timeline without clean_showcase still includes all 6 non-trashed items
    r_all = owner.get("/api/photos/items")
    assert r_all.status_code == 200, r_all.text
    assert r_all.json()["total"] == 6

    # Initial briefing picks portrait.jpg (#6) over all 4 duds and over plain lake.jpg (#5)
    b1 = owner.get("/api/system/daily-briefing")
    assert b1.status_code == 200, b1.text
    feat1 = b1.json()["photos"]["featured"]
    assert feat1 is not None
    assert feat1["id"] == portrait_id
    assert feat1["filename"] == "portrait.jpg"

    # Skip for today -> swaps immediately to clean lake.jpg (#5), ignoring all 4 duds
    r_skip = owner.post(
        "/api/system/daily-briefing/photo/action",
        json={"photo_id": portrait_id, "action": "skip"},
    )
    assert r_skip.status_code == 200, r_skip.text
    feat2 = r_skip.json()["featured"]
    assert feat2 is not None
    assert feat2["id"] == lake_id
    assert feat2["filename"] == "lake.jpg"

    # Subsequent GET keeps portrait.jpg skipped for today
    b2 = owner.get("/api/system/daily-briefing")
    assert b2.status_code == 200
    assert b2.json()["photos"]["featured"]["id"] == lake_id

    # Permanent reject ("Hide forever") marks lake.jpg flag='reject' and refuses to fall back to duds
    r_rej = owner.post(
        "/api/system/daily-briefing/photo/action",
        json={"photo_id": lake_id, "action": "reject"},
    )
    assert r_rej.status_code == 200, r_rej.text
    assert r_rej.json()["featured"] is None

    pconn2 = photos_db.get_photos_connection(photos_root)
    try:
        lake_row = pconn2.execute("SELECT flag FROM photos WHERE id = ?", (lake_id,)).fetchone()
        assert lake_row is not None and lake_row["flag"] == "reject"
    finally:
        pconn2.close()


def test_daily_briefing_great_reads_cache_and_cycling(briefing_clients, monkeypatch):
    from app.core import great_reads

    _, owner, _ = briefing_clients

    quanta_rss = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/" xmlns:dc="http://purl.org/dc/elements/1.1/">
      <channel>
        <item>
          <title>How Prime Numbers Hide in Quantum Systems</title>
          <link>https://www.quantamagazine.org/primes-quantum-1</link>
          <dc:creator>Jordana Cepelewicz</dc:creator>
          <description><![CDATA[<p>A surprising bridge between zeta zeros and energy levels. Read more...</p>]]></description>
          <media:content url="https://www.quantamagazine.org/img/primes.webp" type="image/webp" />
        </item>
      </channel>
    </rss>"""

    atlas_rss = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <item>
          <title>The Clockwork Library Under Prague</title>
          <link>https://www.atlasobscura.com/places/prague-clockwork</link>
          <description><![CDATA[<img src="https://img.atlasobscura.com/clockwork.jpg" />Hidden beneath cobblestones lies an 18th-century mechanical archive.]]></description>
        </item>
      </channel>
    </rss>"""

    class _FakeResp:
        def __init__(self, status_code: int, text: str = "", json_data=None):
            self.status_code = status_code
            self.text = text
            self._json = json_data
            self.encoding = "utf-8"

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

        def json(self):
            return self._json

    calls = []

    def fake_get(url, headers=None, timeout=8):
        calls.append(url)
        if "quantamagazine" in url:
            return _FakeResp(200, text=quanta_rss)
        if "atlasobscura" in url:
            return _FakeResp(200, text=atlas_rss)
        if "api.wikimedia.org" in url:
            return _FakeResp(
                200,
                json_data={
                    "tfa": {
                        "normalizedtitle": "Antikythera mechanism",
                        "extract": "An ancient Greek hand-powered orrery used to predict astronomical positions.",
                        "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Antikythera_mechanism"}},
                        "thumbnail": {"source": "https://upload.wikimedia.org/antikythera.jpg"},
                    }
                },
            )
        return _FakeResp(503, text="")

    monkeypatch.setattr(great_reads.requests, "get", fake_get)

    # 1. GET /api/system/daily-briefing never makes outbound HTTP calls
    b0 = owner.get("/api/system/daily-briefing")
    assert b0.status_code == 200, b0.text
    assert calls == []
    assert b0.json()["great_reads"]["featured"] is None
    assert b0.json()["great_reads"]["stale"] is True

    # 2. Refresh great reads populates SQLite cache across free sources
    r_gr = owner.get("/api/system/daily-briefing/great-reads")
    assert r_gr.status_code == 200, r_gr.text
    d1 = r_gr.json()
    assert d1["stale"] is False
    assert d1["pool_count"] == 3
    assert d1["cursor"] == 0
    assert d1["featured"]["source"] == "Quanta Magazine"
    assert d1["featured"]["author"] == "Jordana Cepelewicz"
    assert d1["featured"]["image_url"] == "https://www.quantamagazine.org/img/primes.webp"
    assert len(d1["more_reads"]) == 2
    assert len(calls) == 10

    # 3. Second call without force uses SQLite cache (0 outbound HTTP calls)
    r_gr_cached = owner.get("/api/system/daily-briefing/great-reads")
    assert r_gr_cached.status_code == 200
    assert r_gr_cached.json()["featured"]["title"] == d1["featured"]["title"]
    assert len(calls) == 10

    # 4. Cycling advances to Atlas Obscura (0 outbound HTTP calls) and persists on /daily-briefing
    r_cyc = owner.post("/api/system/daily-briefing/great-reads/cycle")
    assert r_cyc.status_code == 200, r_cyc.text
    d2 = r_cyc.json()
    assert d2["cursor"] == 1
    assert d2["featured"]["source"] == "Atlas Obscura"
    assert d2["featured"]["image_url"] == "https://img.atlasobscura.com/clockwork.jpg"
    assert len(calls) == 10

    b1 = owner.get("/api/system/daily-briefing")
    assert b1.status_code == 200
    assert b1.json()["great_reads"]["featured"]["source"] == "Atlas Obscura"
    assert b1.json()["great_reads"]["stale"] is False
    assert len(calls) == 10


def test_daily_briefing_alpha_playbook_macro_and_lock_redaction(briefing_clients):
    _, owner, family = briefing_clients

    # Unlocked owner gets Playbook summary & strict shape inside alpha
    r_owner = owner.get("/api/system/daily-briefing", params={"force": "true"})
    assert r_owner.status_code == 200, r_owner.text
    alpha_open = r_owner.json()["alpha"]
    assert alpha_open["locked"] is False
    assert isinstance(alpha_open["playbook"], dict)
    assert "holdings_count" in alpha_open["playbook"]
    assert "max_holdings" in alpha_open["playbook"]
    assert "deployable_cash_usd" in alpha_open["playbook"]
    assert "breach_count" in alpha_open["playbook"]

    # Configure Alpha Lock PIN so non-localhost family client is locked
    r_pin = owner.post("/api/alpha-lock/setup", json={"pin": "2468"})
    assert r_pin.status_code == 200

    r_fam = family.get("/api/system/daily-briefing", params={"force": "true"})
    assert r_fam.status_code == 200, r_fam.text
    alpha_locked = r_fam.json()["alpha"]
    assert alpha_locked["locked"] is True
    assert "playbook" not in alpha_locked
    assert "macro" not in alpha_locked
    assert "portfolio" not in alpha_locked


def test_daily_briefing_surfaces_dinner_hopper_and_wayfinder_bucket_list(
    briefing_clients, tmp_path, monkeypatch
):
    from app.apps.trips import db as trips_db
    from app.core import daily_briefing

    t_db = tmp_path / "briefing_trips.db"
    monkeypatch.setattr(trips_db, "TRIPS_DB_PATH", t_db)
    trips_db.init_trips_db(t_db)

    core_db, owner, _ = briefing_clients

    # Add an unpinned Dinner Hopper item (without pinning to today)
    r_hop = owner.post(
        "/api/chef/meal-plan",
        json={
            "plan_date": "",
            "meal_slot": "dinner",
            "custom_title": "Miso Glazed Black Cod",
            "use_first": True,
        },
    )
    assert r_hop.status_code == 200, r_hop.text

    # Add a high-priority 'next' Bucket List idea in Wayfinder
    tconn = trips_db.get_trips_connection(t_db)
    try:
        tconn.execute(
            """
            INSERT INTO trip_ideas (title, destination_city, destination_state, target_season, est_days, priority, created_at)
            VALUES ('Acadia Fall Foliage', 'Bar Harbor', 'ME', 'Fall', 4, 'next', '2026-12-18T00:00:00Z')
            """
        )
        tconn.commit()
    finally:
        tconn.close()

    res = owner.get("/api/system/daily-briefing", params={"force": "true"})
    assert res.status_code == 200, res.text
    payload = res.json()

    chef_sec = payload["chef"]
    assert chef_sec["hopper_count"] >= 1
    assert any(
        h["title"] == "Miso Glazed Black Cod" and h["use_first"] is True
        for h in chef_sec["hopper_active"]
    )

    trips_sec = payload["trips"]
    assert trips_sec["bucket_count"] >= 1
    assert any(
        b["title"] == "Acadia Fall Foliage" and b["priority"] == "next"
        for b in trips_sec["bucket_next"]
    )

    spoken = daily_briefing.build_briefing_spoken_script(payload)
    assert "Dinner Hopper" in spoken
    assert "Miso Glazed Black Cod" in spoken

    tg = daily_briefing.format_daily_briefing_telegram(payload)
    assert "Hopper" in tg
    assert "Miso Glazed Black Cod" in tg

