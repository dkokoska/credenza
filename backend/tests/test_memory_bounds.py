from datetime import datetime, timedelta, timezone
import inspect
import io
import sqlite3
from types import SimpleNamespace

from PIL import Image
import pytest

from app.apps.chef import ai_chef, ingest as chef_ingest, photo_painter
from app.apps.sidequest import live_position
from app.apps.stocks import filings, market_data
from app.core import daily_briefing, desk_streams, desk_weather, llm, scheduler


def test_flux_single_shot_defaults_to_unload_and_unloads_on_success_and_error(monkeypatch):
    sig = inspect.signature(photo_painter.generate_dish_photo_local_flux)
    assert sig.parameters["unload_after"].default is True

    calls = {"unload": 0}
    monkeypatch.setattr(photo_painter, "get_recipe", lambda conn, rid: {"id": rid, "title": "Test Dish", "ingredients": []})
    monkeypatch.setattr(photo_painter, "build_food_photo_prompt", lambda rec: "test prompt")
    monkeypatch.setattr(photo_painter, "_render_flux_pil_image", lambda prompt: Image.new("RGB", (8, 8), "red"))
    monkeypatch.setattr(photo_painter, "_save_generated_dish_webp", lambda conn, rid, img: "/api/chef/media/test.webp")
    monkeypatch.setattr(photo_painter, "unload_flux_pipeline", lambda: calls.__setitem__("unload", calls["unload"] + 1))

    res = photo_painter.generate_dish_photo_local_flux(object(), 1)
    assert res["id"] == 1
    assert calls["unload"] == 1

    # Also unloads if rendering raises
    def _boom(_prompt):
        raise RuntimeError("cuda oom")

    monkeypatch.setattr(photo_painter, "_render_flux_pil_image", _boom)
    with pytest.raises(RuntimeError, match="cuda oom"):
        photo_painter.generate_dish_photo_local_flux(object(), 1)
    assert calls["unload"] == 2

    # Explicit unload_after=False (used by batch loop) skips per-image unload
    monkeypatch.setattr(photo_painter, "_render_flux_pil_image", lambda prompt: Image.new("RGB", (8, 8), "blue"))
    photo_painter.generate_dish_photo_local_flux(object(), 1, unload_after=False)
    assert calls["unload"] == 2


def test_ai_chef_single_shot_local_photo_unloads_flux(monkeypatch):
    seen_unload = []
    monkeypatch.setattr(ai_chef, "get_recipe", lambda conn, rid: {"id": rid, "title": "Pasta", "ingredients": []})

    def _fake_flux(conn, rid, *, unload_after=False):
        seen_unload.append(unload_after)
        return {"id": rid, "image_url": "/api/chef/media/test.webp"}

    monkeypatch.setattr(photo_painter, "generate_dish_photo_local_flux", _fake_flux)
    monkeypatch.setattr(photo_painter, "is_local_flux_available", lambda: {"ready": True})

    ai_chef.generate_recipe_dish_photo(object(), object(), recipe_id=7, provider="local")
    ai_chef.generate_recipe_dish_photo(object(), object(), recipe_id=8, provider="auto")
    assert seen_unload == [True, True]


def test_submissions_cache_prunes_expired_and_caps_entries(monkeypatch):
    filings._SUBMISSIONS_CACHE.clear()
    try:
        stale_ts = datetime.now(timezone.utc) - timedelta(seconds=filings._FILINGS_TTL_SECONDS + 10)
        filings._SUBMISSIONS_CACHE["0000000000"] = (stale_ts, {"cik": "0000000000"})

        class _FakeResp:
            status_code = 200

            def __init__(self, cik):
                self._cik = cik

            def json(self):
                return {"cik": self._cik}

        monkeypatch.setattr(
            filings.requests,
            "get",
            lambda url, headers=None, timeout=12: _FakeResp(url.split("CIK")[-1].split(".")[0]),
        )

        total = filings._MAX_SUBMISSIONS_ENTRIES + 6
        for i in range(1, total + 1):
            cik = str(i).zfill(10)
            filings._get_submissions_json(cik)

        assert "0000000000" not in filings._SUBMISSIONS_CACHE
        assert len(filings._SUBMISSIONS_CACHE) == filings._MAX_SUBMISSIONS_ENTRIES
        assert str(total).zfill(10) in filings._SUBMISSIONS_CACHE
    finally:
        filings._SUBMISSIONS_CACHE.clear()


def test_briefing_audio_cache_evicts_prior_dates_and_caps_entries(monkeypatch):
    daily_briefing._BRIEFING_AUDIO_CACHE.clear()
    try:
        day1_dt = datetime(2026, 12, 25, 14, 0, tzinfo=timezone.utc)
        day2_dt = datetime(2026, 12, 26, 14, 0, tzinfo=timezone.utc)

        def _fake_build(core_conn, *, alpha_unlocked, include_live_sports=False, now_utc=None):
            date_et = now_utc.strftime("%Y-%m-%d")
            return {
                "meta": {"date_et": date_et, "date_label": date_et, "greeting": "Good morning"},
                "editorial": {"headline": f"Lead {date_et}", "body": "Briefing body."},
            }

        monkeypatch.setattr(daily_briefing, "build_daily_briefing", _fake_build)
        monkeypatch.setattr(llm, "call_gemini_tts_wav", lambda conn, script, voice, style: (b"RIFFwav", "gemini-tts"))

        daily_briefing.synthesize_daily_briefing_audio(object(), alpha_unlocked=False, voice="Charon", now_utc=day1_dt)
        assert any(k[0] == "2026-12-25" for k in daily_briefing._BRIEFING_AUDIO_CACHE)

        # Filling day 2 evicts day 1 and caps at _MAX_BRIEFING_AUDIO_ENTRIES
        voices = ["Charon", "Kore", "Puck", "Fenrir", "Aoede", "Orus"]
        for v in voices:
            daily_briefing.synthesize_daily_briefing_audio(object(), alpha_unlocked=False, voice=v, now_utc=day2_dt)

        assert all(k[0] == "2026-12-26" for k in daily_briefing._BRIEFING_AUDIO_CACHE)
        assert len(daily_briefing._BRIEFING_AUDIO_CACHE) == daily_briefing._MAX_BRIEFING_AUDIO_ENTRIES
    finally:
        daily_briefing._BRIEFING_AUDIO_CACHE.clear()


def test_small_backend_caches_are_bounded(monkeypatch):
    # desk_streams
    desk_streams._DESK_STREAM_CACHE.clear()
    try:
        for i in range(desk_streams._MAX_DESK_STREAM_ENTRIES + 5):
            resp = desk_streams.DeskLiveStreamResolveResponse(
                title=f"Stream {i}",
                channel_name="Chan",
                embed_url="https://example.com/embed",
                watch_url="https://example.com/watch",
                source="test",
            )
            desk_streams._store_desk_stream_cache(f"k-{i}", float(1000 + i), resp)
        assert len(desk_streams._DESK_STREAM_CACHE) == desk_streams._MAX_DESK_STREAM_ENTRIES
    finally:
        desk_streams._DESK_STREAM_CACHE.clear()

    # desk_weather
    desk_weather._WEATHER_CACHE.clear()
    try:
        for i in range(desk_weather._MAX_WEATHER_ENTRIES + 5):
            desk_weather._WEATHER_CACHE[f"old-{i}"] = (1000.0 + i, {"temp": i})
        monkeypatch.setattr(desk_weather.time, "monotonic", lambda: 1000.0 + desk_weather._MAX_WEATHER_ENTRIES + 10)
        monkeypatch.setattr(
            desk_weather.requests,
            "get",
            lambda *a, **kw: SimpleNamespace(
                status_code=200,
                raise_for_status=lambda: None,
                json=lambda: {
                    "current": {"temperature_2m": 70.0, "apparent_temperature": 69.0, "relative_humidity_2m": 50, "wind_speed_10m": 5.0, "wind_direction_10m": 180, "weather_code": 0, "is_day": 1},
                    "daily": {"time": ["2026-12-26"], "weather_code": [0], "temperature_2m_max": [75.0], "temperature_2m_min": [55.0], "precipitation_probability_max": [0]},
                    "hourly": {"time": ["2026-12-26T12:00"], "temperature_2m": [70.0], "weather_code": [0], "precipitation_probability": [0]},
                },
            ),
        )
        monkeypatch.setattr(desk_weather, "_reverse_geocode_label", lambda _lat, _lon: "Test")
        desk_weather.get_desk_weather(lat=40.0, lon=-74.0, force=True)
        assert len(desk_weather._WEATHER_CACHE) <= desk_weather._MAX_WEATHER_ENTRIES
    finally:
        desk_weather._WEATHER_CACHE.clear()

    # live_position
    live_position._BELLWRIGHT_POS_CACHE.clear()
    try:
        for i in range(live_position._MAX_BELLWRIGHT_POS_ENTRIES + 5):
            live_position._store_bellwright_pos_cache(f"save-{i}", i, {"x": i})
        assert len(live_position._BELLWRIGHT_POS_CACHE) == live_position._MAX_BELLWRIGHT_POS_ENTRIES
    finally:
        live_position._BELLWRIGHT_POS_CACHE.clear()

    # market_data _EXT_QUOTE_CACHE
    market_data.clear_extended_quote_cache()
    try:
        now_m = market_data.time.monotonic()
        with market_data._EXT_QUOTE_LOCK:
            for i in range(market_data._MAX_EXT_QUOTE_ENTRIES + 10):
                market_data._EXT_QUOTE_CACHE[f"T{i}"] = (now_m - 1.0 + i * 0.0001, {"price": float(i)})
        monkeypatch.setattr(market_data, "_fetch_single_extended_quote", lambda sym: {"price": 100.0})
        market_data.fetch_extended_quotes(["NEW1"])
        assert len(market_data._EXT_QUOTE_CACHE) == market_data._MAX_EXT_QUOTE_ENTRIES
        assert "NEW1" in market_data._EXT_QUOTE_CACHE
    finally:
        market_data.clear_extended_quote_cache()


def test_scheduler_executors_lazy_init_and_shutdown():
    scheduler._shutdown_lane_executors()
    assert scheduler._FAST_LANE_EXECUTOR is None
    assert scheduler._BATCH_GPU_EXECUTOR is None

    fast_ex = scheduler._get_lane_executor("fast")
    gpu_ex = scheduler._get_lane_executor("batch_gpu")
    assert fast_ex is scheduler._get_lane_executor("fast")
    assert gpu_ex is scheduler._get_lane_executor("batch_gpu")
    assert fast_ex is not gpu_ex

    scheduler._shutdown_lane_executors()
    assert scheduler._FAST_LANE_EXECUTOR is None
    assert scheduler._BATCH_GPU_EXECUTOR is None

    # Can cleanly recreate after shutdown
    fast_ex2 = scheduler._get_lane_executor("fast")
    assert fast_ex2 is not fast_ex
    scheduler._shutdown_lane_executors()


def test_chef_image_bytes_to_jpeg_closes_source_cleanly():
    buf = io.BytesIO()
    Image.new("RGBA", (32, 32), (12, 34, 56, 255)).save(buf, format="PNG")
    out_bytes = chef_ingest._image_bytes_to_jpeg(buf.getvalue())
    with Image.open(io.BytesIO(out_bytes)) as parsed:
        assert parsed.format == "JPEG"
        assert parsed.mode == "RGB"
        assert parsed.size == (32, 32)


def test_mem_guard_trim_and_thread_cap(monkeypatch):
    import sys
    from app.core import mem_guard

    assert isinstance(mem_guard.trim_process_memory(), bool)

    monkeypatch.setenv("CREDENZA_ML_THREADS", "6")
    assert mem_guard.resolve_ml_thread_cap() == 6

    monkeypatch.setenv("CREDENZA_ML_THREADS", "99")
    assert mem_guard.resolve_ml_thread_cap() == 16

    monkeypatch.delenv("CREDENZA_ML_THREADS", raising=False)
    monkeypatch.setenv("OMP_NUM_THREADS", "3")
    assert mem_guard.resolve_ml_thread_cap() == 3

    seen = []
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(set_num_threads=lambda n: seen.append(n)))
    assert mem_guard.cap_torch_threads() == 3
    assert seen == [3]

    # Handles mock torch objects lacking set_num_threads cleanly
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace())
    assert mem_guard.cap_torch_threads(2) is None


def test_flux_batch_subprocess_mode_updates_db_and_state(monkeypatch, tmp_path):
    updated_rows = []
    monkeypatch.setattr(photo_painter, "select_priority_photo_candidates", lambda conn, tier, limit: [101, 102])
    monkeypatch.setattr(
        photo_painter,
        "get_recipe",
        lambda conn, rid: {"id": rid, "title": f"Dish {rid}", "ingredients": []},
    )
    monkeypatch.setattr(photo_painter, "build_food_photo_prompt", lambda rec: f"prompt {rec['id']}")
    monkeypatch.setattr(photo_painter, "_should_use_flux_subprocess", lambda: True)
    monkeypatch.setattr(photo_painter, "_release_ollama_vram_if_needed", lambda *a, **kw: False)
    monkeypatch.setattr(photo_painter, "is_interactive_local_llm_busy", lambda: False)
    monkeypatch.setattr(
        photo_painter,
        "update_recipe",
        lambda conn, rid, patch: updated_rows.append((rid, patch["image_url"])),
    )
    monkeypatch.setattr(photo_painter.chef_db, "CHEF_MEDIA_DIR", tmp_path)

    def _fake_spawn(payload, *, on_event=None, should_stop=None):
        assert payload["single_shot"] is False
        assert len(payload["items"]) == 2
        if on_event:
            on_event({"event": "mode", "execution_mode": "gpu_pinned_4bit", "gpu_batch_size": 2})
            on_event({"event": "current", "title": "Dish 101"})
            on_event({"event": "saved", "recipe_id": 101, "fname": "recipe_101_flux_aa.webp", "avg_sec_per_image": 1.2})
            on_event({"event": "saved", "recipe_id": 102, "fname": "recipe_102_flux_bb.webp", "avg_sec_per_image": 1.1})
            on_event({"event": "done", "completed": 2, "failed": 0, "execution_mode": "gpu_pinned_4bit", "gpu_batch_size": 2, "avg_sec_per_image": 1.1, "error": ""})
        return {
            "completed": 2,
            "failed": 0,
            "deferred": False,
            "error": "",
            "avg_sec_per_image": 1.1,
            "execution_mode": "gpu_pinned_4bit",
            "gpu_batch_size": 2,
        }

    monkeypatch.setattr(photo_painter, "_spawn_flux_worker_subprocess", _fake_spawn)

    res = photo_painter.run_local_flux_photo_batch(object(), limit=2, tier="priority", gpu_batch_size=2)
    assert res["completed"] == 2
    assert res["failed"] == 0
    assert res["execution_mode"] == "gpu_pinned_4bit"
    assert updated_rows == [
        (101, "/api/chef/media/recipe_101_flux_aa.webp"),
        (102, "/api/chef/media/recipe_102_flux_bb.webp"),
    ]
    assert photo_painter._BATCH_STATE["running"] is False
    assert photo_painter._BATCH_STATE["completed"] == 2


def test_sitroom_gdelt_loop_respects_wall_clock_budget(monkeypatch):
    from app.apps.sitroom import intel

    fetched_theaters = []
    clock = {"now": 100.0}

    monkeypatch.setattr(intel, "get_all_theaters", lambda conn: [{"id": "t1"}, {"id": "t2"}, {"id": "t3"}])
    monkeypatch.setattr(intel, "fetch_osint_news", lambda *a, **kw: ([], None, False))
    monkeypatch.setattr(intel, "fetch_polymarket_markets", lambda *a, **kw: ([], "2026-12-31T00:00:00Z", False))
    monkeypatch.setattr(intel, "fetch_gdelt_geo_events", lambda *a, **kw: ([], False))
    monkeypatch.setattr(intel, "_is_gdelt_in_cooldown", lambda _now: False)
    monkeypatch.setattr(intel.time, "monotonic", lambda: clock["now"])

    def _fake_tl(tid, **kw):
        fetched_theaters.append(tid)
        clock["now"] += 200.0
        return ([{"t": 1}], False)

    monkeypatch.setattr(intel, "fetch_gdelt_timeline", _fake_tl)

    summary = intel._run_refresh_pipeline(
        object(),
        include_market=False,
        include_gdelt=True,
        gdelt_pace_seconds=0.0,
        gdelt_budget_seconds=180.0,
    )
    assert fetched_theaters == ["t1"]
    assert summary.get("gdelt_budget_exhausted") is True
