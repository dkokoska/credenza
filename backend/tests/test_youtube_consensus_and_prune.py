"""Offline tests for 90d YouTube commentary pruning and 30d trend consensus synthesis."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json

from fastapi.testclient import TestClient
import pytest

from app.apps.stocks import youtube
from app.apps.stocks.db import get_alpha_connection, reset_alpha_db_state
from app.core import database
from app.main import app


def _setup_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_alpha.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    monkeypatch.setenv("ALPHA_DB_PATH", str(db_file))
    monkeypatch.setenv("CREDENZA_TESTING", "1")
    reset_alpha_db_state()
    return get_alpha_connection()


def _insert_yt(conn, vid: str, sym: str, stance: str, days_ago: int):
    now = datetime.now(timezone.utc)
    pub = (now - timedelta(days=days_ago)).isoformat()
    conn.execute(
        """
        INSERT INTO youtube_analyses (
            video_id, title, channel_name, published_at, thumbnail_url, video_url,
            stance, summary, thesis_json, risks_json, valuation_notes_json,
            tickers_json, transcript_excerpt, model_used, analyzed_at
        ) VALUES (?, ?, ?, ?, '', ?, ?, ?, '[]', '[]', '[]', ?, '', 'local', ?)
        """,
        (
            vid,
            f"{sym} video {vid}",
            "Analyst Ch",
            pub,
            f"https://www.youtube.com/watch?v={vid}",
            stance,
            f"{sym} thesis summary {stance}",
            json.dumps([sym]),
            pub,
        ),
    )
    conn.commit()


def test_prune_old_youtube_analyses(tmp_path, monkeypatch):
    conn = _setup_db(tmp_path, monkeypatch)
    try:
        _insert_yt(conn, "oldvid00001", "AMZN", "Bullish", days_ago=120)
        _insert_yt(conn, "newvid00001", "AMZN", "Bullish", days_ago=10)
        pruned = youtube.prune_old_youtube_analyses(conn, max_age_days=90)
        assert pruned == 1
        rows = conn.execute("SELECT video_id FROM youtube_analyses").fetchall()
        assert [r[0] for r in rows] == ["newvid00001"]
    finally:
        conn.close()


def test_synthesize_youtube_consensus_trends_and_caching(tmp_path, monkeypatch):
    conn = _setup_db(tmp_path, monkeypatch)
    try:
        # Earlier window (15-25d ago): 0% bullish (2 Bearish)
        _insert_yt(conn, "earvid00001", "AMZN", "Bearish", days_ago=22)
        _insert_yt(conn, "earvid00002", "AMZN", "Bearish", days_ago=18)
        # Recent window (<=10d ago): 100% bullish (3 Bullish)
        _insert_yt(conn, "recvid00001", "AMZN", "Bullish", days_ago=2)
        _insert_yt(conn, "recvid00002", "AMZN", "Bullish", days_ago=4)
        _insert_yt(conn, "recvid00003", "AMZN", "Bullish", days_ago=6)

        calls = {"n": 0}

        def fake_local(c, prompt, temperature=0.2, timeout=90):
            calls["n"] += 1
            return (
                {
                    "headline": "Sentiment flipped bullish on AWS margins.",
                    "sentiment_trend": "Improving",
                    "trend_summary": "Creators moved from valuation concern to margin optimism.",
                    "bull_themes": ["AWS margin expansion", "Ad growth"],
                    "bear_themes": ["High CapEx"],
                    "emerging_catalysts": ["Custom Trainium adoption"],
                },
                "local:test",
            )

        monkeypatch.setattr(youtube, "call_local_loaded_json", fake_local)

        res1 = youtube.synthesize_youtube_consensus(conn, "AMZN", days=30)
        assert res1["cached"] is False
        assert res1["stats"]["total_videos"] == 5
        assert res1["stats"]["bullish_pct"] == pytest.approx(60.0)
        assert res1["stats"]["recent_bullish_pct"] == pytest.approx(100.0)
        assert res1["stats"]["earlier_bullish_pct"] == pytest.approx(0.0)
        assert res1["stats"]["quantitative_trend"] == "Improving"
        assert res1["sentiment_trend"] == "Improving"
        assert calls["n"] == 1

        # Second call served strictly from cache
        res2 = youtube.synthesize_youtube_consensus(conn, "AMZN", days=30)
        assert res2["cached"] is True
        assert calls["n"] == 1

        # Force refresh calls LLM again
        res3 = youtube.synthesize_youtube_consensus(conn, "AMZN", days=30, force_refresh=True)
        assert res3["cached"] is False
        assert calls["n"] == 2
    finally:
        conn.close()

    client = TestClient(app)
    r_get = client.get("/api/youtube/consensus/AMZN?days=30")
    assert r_get.status_code == 200
    assert r_get.json()["headline"] == "Sentiment flipped bullish on AWS margins."

    r_post = client.post("/api/youtube/consensus/AMZN", json={"days": 30, "force_refresh": False})
    assert r_post.status_code == 200
    assert r_post.json()["cached"] is True
