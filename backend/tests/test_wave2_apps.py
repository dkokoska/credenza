from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3

import numpy as np
import pytest

from app.apps.photos import db as photos_db, similarity as photos_sim
from app.apps.sidequest import db as sq_db, library_extras
from app.apps.stocks import ai as stocks_ai, portfolio as stocks_portfolio
from app.apps.trips import db as trips_db, footprint as trips_footprint
from app.apps.watchroom import catalog as wr_catalog, schema as wr_schema
from app.core import database as core_db


def test_darkroom_siglip_semantic_search_and_fallback(tmp_path, monkeypatch):
    root = tmp_path / "vault"
    photos_db.init_photos_db(root)
    pconn = photos_db.get_photos_connection(root)
    try:
        now = datetime.now(timezone.utc).isoformat()
        for idx, (fname, caption) in enumerate([( "beach.jpg", "sunset at the beach"), ("cake.jpg", "birthday cake candles")], start=1):
            pconn.execute(
                """
                INSERT INTO photos (rel_path, filename, ext, folder_rel, sha256, dhash, file_size, file_mtime,
                                    captured_at, captured_date, year_month, month_day, ai_caption, ai_tags_json, user_tags_json, created_at, updated_at)
                VALUES (?, ?, '.jpg', '', ?, '0', 100, 1.0, ?, '2026-01-01', '2026-01', '01-01', ?, '[]', '[]', ?, ?)
                """,
                (fname, fname, f"sha-{idx}", now, caption, now, now),
            )
        pconn.commit()

        # Fallback keyword search when 0 SigLIP vectors exist
        fb = photos_sim.semantic_text_search(pconn, "birthday cake")
        assert fb["visual_ready"] is False
        assert fb["results"][0]["item"]["filename"] == "cake.jpg"

        # With SigLIP embeddings + mocked CPU text encoder
        v_beach = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
        v_cake = np.array([0.0, 1.0, 0.0, 0.0], dtype=np.float32)
        pconn.execute(
            "INSERT INTO photo_visual_embeddings (photo_id, model, dim, embedding_blob, updated_at) VALUES (1, ?, 4, ?, ?)",
            (photos_sim.VISUAL_MODEL_NAME, v_beach.astype(np.float16).tobytes(), now),
        )
        pconn.execute(
            "INSERT INTO photo_visual_embeddings (photo_id, model, dim, embedding_blob, updated_at) VALUES (2, ?, 4, ?, ?)",
            (photos_sim.VISUAL_MODEL_NAME, v_cake.astype(np.float16).tobytes(), now),
        )
        pconn.commit()

        monkeypatch.setattr(photos_sim, "encode_text_query", lambda q: np.array([0.24, 0.0, 0.0, 0.0], dtype=np.float32))
        res = photos_sim.semantic_text_search(pconn, "ocean horizon")
        assert res["visual_ready"] is True
        assert res["results"][0]["item"]["filename"] == "beach.jpg"

        # Verify photo_album_shares table exists
        cols = {r[1] for r in pconn.execute("PRAGMA table_info(photo_album_shares)").fetchall()}
        assert {"token", "album_id", "revoked", "expires_at"}.issubset(cols)
    finally:
        pconn.close()


def test_alpha_twr_mwr_xray_and_committee_lens(monkeypatch):
    # Pure TWR & MWR with a mid-period $50k external deposit
    pts = [
        {"date": "2026-01-01", "total_value": 100_000.0},
        {"date": "2026-02-01", "total_value": 160_000.0},  # +10k gain + 50k deposit => +10%
        {"date": "2026-03-01", "total_value": 176_000.0},  # +10% on 160k => 1.1*1.1-1 = +21%
    ]
    twr = stocks_portfolio.compute_twr_pct(pts, {"2026-02-01": 50_000.0})
    assert twr == pytest.approx(21.0, abs=0.1)

    mwr = stocks_portfolio.compute_mwr_irr_pct(pts, {"2026-02-01": 50_000.0})
    assert mwr is not None and mwr > 0

    # ETF Look-Through X-Ray merges direct + indirect QQQ exposure and warns on overlap
    monkeypatch.setattr(
        stocks_portfolio,
        "get_portfolio_summary",
        lambda conn: {
            "total_value": 100_000.0,
            "holdings": [
                {"symbol": "NVDA", "name": "NVIDIA", "sector": "Technology", "market_value": 12_000.0},
                {"symbol": "QQQ", "name": "Invesco QQQ", "sector": "ETF", "market_value": 50_000.0},
            ],
        },
    )
    xray = stocks_portfolio.get_portfolio_xray(None)
    nvda = next(s for s in xray["combined_top_stocks"] if s["symbol"] == "NVDA")
    assert nvda["direct_pct"] == pytest.approx(12.0, abs=0.1)
    assert nvda["etf_indirect_pct"] > 3.5
    assert any(w["symbol"] == "NVDA" for w in xray["overlap_warnings"])

    assert stocks_ai.normalize_memo_lens("committee") == "committee"
    assert "committee" in stocks_ai._MEMO_LENS_INSTRUCTIONS


def test_wayfinder_travel_footprint_clusters_and_manual_states(tmp_path):
    trips_file = tmp_path / "trips.db"
    trips_db.init_trips_db(trips_file)
    tconn = trips_db.get_trips_connection(trips_file)

    photos_root = tmp_path / "vault"
    photos_db.init_photos_db(photos_root)
    pconn = photos_db.get_photos_connection(photos_root)
    try:
        # Insert GPS photos in USVI (18.33, -64.80) and Florida (26.45, -81.95)
        now = datetime.now(timezone.utc).isoformat()
        pconn.execute(
            """
            INSERT INTO photos (rel_path, filename, ext, folder_rel, sha256, dhash, file_size, file_mtime,
                                captured_at, captured_date, year_month, month_day, gps_lat, gps_lon, location_label, created_at, updated_at)
            VALUES ('a.jpg', 'a.jpg', '.jpg', '', 'sa', '0', 100, 1.0, '2025-03-10T12:00:00Z', '2025-03-10', '2025-03', '03-10', 18.33, -64.80, '18.33°N, 64.80°W', ?, ?),
                   ('b.jpg', 'b.jpg', '.jpg', '', 'sb', '0', 100, 1.0, '2024-07-04T12:00:00Z', '2024-07-04', '2024-07', '07-04', 26.45, -81.95, '26.45°N, 81.95°W', ?, ?)
            """,
            (now, now, now, now),
        )
        pconn.commit()

        trips_footprint.upsert_manual_visited_place(tconn, code="CO", kind="us_state", name="Colorado", visited_year=2022)
        fp = trips_footprint.build_travel_footprint(tconn, photos_conn=pconn)
        assert fp["stats"]["total_gps_photos"] == 2
        assert any(s["code"] == "FL" and "photo" in s["sources"] for s in fp["us_states"])
        assert any(s["code"] == "CO" and s["is_manual"] is True for s in fp["us_states"])
        assert any(c["code"] == "VI" for c in fp["countries"])

        assert trips_footprint.delete_manual_visited_place(tconn, "CO") is True
    finally:
        pconn.close()
        tconn.close()


def test_sidequest_cross_store_import_wrapped_and_watchroom_value(tmp_path):
    # Sidequest
    sq_file = tmp_path / "sidequest.db"
    sq_db.init_sidequest_db(sq_file)
    sconn = sq_db.get_sidequest_connection(sq_file)
    try:
        now = datetime.now(timezone.utc).isoformat()
        sconn.execute(
            "INSERT INTO sq_library_games (steam_appid, title, title_norm, platform, playtime_forever_min, status, hidden, created_at, updated_at) VALUES (1145360, 'Hades', 'hades', 'steam', 1800, 'completed', 0, ?, ?)",
            (now, now),
        )
        sconn.execute(
            "INSERT INTO sq_wishlist_items (steam_appid, title, title_norm, price_formatted, updated_at) VALUES (999, 'Control', 'control', '$29.99', ?)",
            (now,),
        )
        sconn.commit()

        imp = library_extras.import_external_library(
            sconn,
            platform="epic",
            fmt="csv",
            content="title,hours,status\nHades,0,backlog\nControl,5,playing\n",
        )
        assert imp["imported"] == 2
        assert any(d["title"] == "Hades" for d in imp["duplicates_found"])
        assert any(w["title"] == "Control" for w in imp["wishlist_overlaps"])

        wrapped = library_extras.compute_sidequest_wrapped(sconn)
        assert wrapped["total_games"] >= 3
        assert len(wrapped["cross_store_duplicates"]) == 1
        assert len(wrapped["wishlist_overlaps"]) == 1
    finally:
        sconn.close()

    # Tube subscription cost & Wrapped
    core_file = tmp_path / "stockpicker.db"
    core_db.init_db(core_file)
    wconn = core_db.get_connection(core_file)
    try:
        wr_schema.init_watchroom_schema(wconn)
        wr_catalog.toggle_subscription(wconn, "netflix", enabled=True, monthly_cost=20.0)
        wr_catalog.toggle_subscription(wconn, "appletv", enabled=True, monthly_cost=10.0)
        wconn.execute(
            """
            INSERT INTO watchroom_queue (source, media_type, external_id, title, services_json, status, user_rating, watched_episodes_json, updated_at)
            VALUES ('tmdb', 'tv', '1', 'Show A', '["netflix"]', 'watched', 9, '["1x1","1x2"]', ?)
            """,
            (datetime.now(timezone.utc).isoformat(),),
        )
        wconn.commit()

        wrapped = wr_catalog.compute_watch_wrapped(wconn)
        assert wrapped["watched_count"] == 1
        assert wrapped["total_episodes_watched"] == 2
        assert wrapped["total_monthly_spend"] == pytest.approx(30.0, abs=0.01)
        nf = next(s for s in wrapped["by_service"] if s["service_id"] == "netflix")
        ap = next(s for s in wrapped["by_service"] if s["service_id"] == "appletv")
        assert nf["cost_per_watched"] == pytest.approx(20.0, abs=0.01)
        assert ap["underused"] is True
    finally:
        wconn.close()
