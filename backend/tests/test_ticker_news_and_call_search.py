from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.stocks import filings as filings_mod
from app.apps.stocks import news as news_mod
from app.apps.stocks.routers import stocks as stocks_router
from app.core import database


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_ticker_news_call_search.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db(db_file)
    stocks_router._CATALYSTS_CACHE.clear()

    async def noop_loop():
        return

    monkeypatch.setattr(main, "_background_refresh_loop", noop_loop)
    with TestClient(main.app) as client:
        yield client


def test_wsj_news_for_stock_direct_only_drops_macro_and_sector(monkeypatch):
    fake_feed = {
        "articles": [
            {
                "title": "Core inflation accelerated to a three-year high",
                "summary": "Fed preferred PCE gauge ticked up.",
                "publisher": "CNBC",
                "link": "https://example.com/macro",
                "published_at": "2026-12-23T10:16:00+00:00",
                "tickers": [],
                "relevance_tier": "macro",
                "relevance_score": 35,
                "relevance_reason": "Macro · Fed & Economy",
            },
            {
                "title": "Biotech rally widens after FDA update",
                "summary": "Healthcare clinical trial stocks rose.",
                "publisher": "WSJ",
                "link": "https://example.com/sector",
                "published_at": "2026-12-24T12:00:00+00:00",
                "tickers": [],
                "relevance_tier": "sector",
                "relevance_score": 65,
                "relevance_reason": "Sector · Healthcare",
            },
        ]
    }
    monkeypatch.setattr(news_mod, "get_wsj_news", lambda conn=None, force_refresh=False: fake_feed)

    strict = news_mod.get_wsj_news_for_stock(
        "BRVE", name="Braveheart Bio, Inc.", sector="Healthcare", direct_only=True
    )
    assert strict == []

    fallback = news_mod.get_wsj_news_for_stock(
        "BRVE", name="Braveheart Bio, Inc.", sector="Healthcare", direct_only=False
    )
    assert len(fallback) == 2
    assert {item["relevance_tier"] for item in fallback} == {"sector", "macro"}


def test_catalysts_endpoint_excludes_macro_filler_for_brve(isolated_client, monkeypatch):
    now_iso = datetime.now(timezone.utc).isoformat()
    with database.get_connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist, data_source, last_updated)
            VALUES ('BRVE', 'BRVE', 'Braveheart Bio, Inc.', 'Healthcare', 0, 1, 'test_seed', ?)
            """,
            (now_iso,),
        )
        conn.commit()

    fake_feed = {
        "articles": [
            {
                "title": "Japan raises rates to fresh 31-year high",
                "summary": "Central bank tightening ripples through bond yields.",
                "publisher": "CNBC",
                "link": "https://example.com/japan",
                "published_at": "2026-12-17T22:58:00+00:00",
                "tickers": [],
                "relevance_tier": "macro",
                "relevance_score": 30,
            },
            {
                "title": "Braveheart Bio reports Phase 2 milestone",
                "summary": "BRVE announced positive interim readout.",
                "publisher": "WSJ",
                "link": "https://example.com/brve-direct",
                "published_at": "2026-12-29T14:00:00+00:00",
                "tickers": ["BRVE"],
                "relevance_tier": "direct",
                "relevance_score": 95,
            },
        ]
    }
    monkeypatch.setattr(news_mod, "get_wsj_news", lambda conn=None, force_refresh=False: fake_feed)
    monkeypatch.setattr(
        stocks_router,
        "fetch_stock_catalysts",
        lambda ysym: {
            "next_earnings_date": "2027-03-01",
            "earnings_history": [],
            "news": [
                {
                    "title": "BRVE Stock Soars 41.5% in a Month",
                    "publisher": "Zacks",
                    "link": "https://example.com/zacks-brve",
                    "published_at": "2026-12-28T10:00:00+00:00",
                }
            ],
            "analyst_targets": None,
            "company_profile": {"company_name": "Braveheart Bio, Inc.", "sector": "Healthcare"},
            "financials_annual": [],
            "financials_quarterly": [],
            "dividend_events": [],
        },
    )

    resp = isolated_client.get("/api/stocks/BRVE/catalysts")
    assert resp.status_code == 200
    titles = [item["title"] for item in resp.json()["news"]]
    assert titles == [
        "Braveheart Bio reports Phase 2 milestone",
        "BRVE Stock Soars 41.5% in a Month",
    ]


def _mock_yt_search_html() -> str:
    payload = {
        "contents": {
            "twoColumnSearchResultsRenderer": {
                "primaryContents": {
                    "sectionListRenderer": {
                        "contents": [
                            {
                                "itemSectionRenderer": {
                                    "contents": [
                                        {
                                            "videoRenderer": {
                                                "videoId": "shortClip11",
                                                "title": {"runs": [{"text": "Quick NVDA recap!"}]},
                                                "ownerText": {"runs": [{"text": "Random Clips"}]},
                                                "publishedTimeText": {"simpleText": "2d ago"},
                                                "lengthText": {"simpleText": "1:45"},
                                                "shortViewCountText": {"simpleText": "3K views"},
                                            }
                                        },
                                        {
                                            "videoRenderer": {
                                                "videoId": "QzLJE9pie-E",
                                                "title": {
                                                    "runs": [{"text": "NVIDIA Corp ($NVDA) Q3 2027 Earnings Call"}]
                                                },
                                                "ownerText": {"runs": [{"text": "Castify Earnings Call"}]},
                                                "publishedTimeText": {"simpleText": "1mo ago"},
                                                "lengthText": {"simpleText": "48:39"},
                                                "shortViewCountText": {"simpleText": "45K views"},
                                            }
                                        },
                                        {
                                            "videoRenderer": {
                                                "videoId": "QzLJE9pie-E",
                                                "title": {"runs": [{"text": "Duplicate entry should be ignored"}]},
                                                "ownerText": {"runs": [{"text": "Dup"}]},
                                                "lengthText": {"simpleText": "48:39"},
                                            }
                                        },
                                    ]
                                }
                            }
                        ]
                    }
                }
            }
        }
    }
    return f"<html><script>var ytInitialData = {json.dumps(payload)};</script></html>"


def test_parse_youtube_search_results_ranks_calls_and_infers_quarter():
    results = filings_mod._parse_youtube_search_results(
        _mock_yt_search_html(),
        symbol="NVDA",
        company_name="NVIDIA Corporation",
        limit=8,
    )
    assert len(results) == 2
    top = results[0]
    assert top["video_id"] == "QzLJE9pie-E"
    assert top["inferred_quarter"] == "Q3 2027"
    assert top["is_likely_call"] is True
    assert top["duration_seconds"] == 2919
    assert top["video_url"] == "https://www.youtube.com/watch?v=QzLJE9pie-E"
    assert results[1]["video_id"] == "shortClip11"
    assert results[1]["is_likely_call"] is False
    assert top["match_score"] > results[1]["match_score"]


def test_earnings_call_search_endpoint_uses_mocked_http(isolated_client, monkeypatch):
    now_iso = datetime.now(timezone.utc).isoformat()
    with database.get_connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (symbol, name, is_benchmark, in_watchlist, data_source, last_updated)
            VALUES ('NVDA', 'NVIDIA Corporation', 0, 1, 'test_seed', ?)
            """,
            (now_iso,),
        )
        conn.commit()

    captured = {}

    def fake_get(url, headers=None, timeout=None):
        captured["url"] = url
        return SimpleNamespace(status_code=200, text=_mock_yt_search_html(), encoding=None)

    monkeypatch.setattr(filings_mod.requests, "get", fake_get)

    resp = isolated_client.get("/api/stocks/NVDA/earnings-call/search")
    assert resp.status_code == 200
    body = resp.json()
    assert body["symbol"] == "NVDA"
    assert "NVIDIA" in body["query"]
    assert "earnings+call" in captured["url"]
    assert len(body["results"]) == 2
    assert body["results"][0]["video_id"] == "QzLJE9pie-E"
    assert body["results"][0]["inferred_quarter"] == "Q3 2027"
