from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile

from ...core.database import get_connection
from ...core.llm import require_gemini_key
from .acled import (
    get_acled_map_points,
    import_acled_bytes,
    sync_acled_aggregated,
)
from .ai_brief import (
    analyze_sitroom_video,
    augment_global_brief,
    generate_global_brief,
    generate_theater_sitrep,
    get_cached_global_brief,
    get_cached_osint_triage,
    get_cached_sitrep,
    get_cached_wire_syntheses,
    run_local_osint_triage,
    synthesize_story_cluster,
)
from .convergence import compute_convergence_alerts
from .dossiers import (
    add_case_item,
    create_case,
    delete_case,
    delete_case_item,
    get_case_detail,
    list_cases,
    synthesize_case_dossier,
    update_case,
    update_case_item,
)
from .watches import (
    add_watch_rule,
    delete_watch_rule,
    evaluate_watch_alerts,
    toggle_watch_rule,
)
from .telemetry import (
    get_federal_register_documents,
    get_internet_outages,
    get_mil_air,
    get_physical_hazards,
    get_telemetry_pulse,
)
from .crosscheck import (
    get_all_theaters_crosscheck,
    get_destination_travel_advisory,
    get_symbol_geopolitical_exposure,
    get_threat_crosscheck,
)
from .domestic_intel import (
    analyze_directive_dossier,
    fetch_local_safety_watch,
    get_acled_config,
    get_domestic_intel_overview,
    save_acled_config,
    save_local_safety_watch_config,
)
from .intel import (
    _get_rss_updated_at,
    add_rss_feed,
    delete_rss_feed,
    fetch_osint_news,
    get_flashpoints_radar,
    get_map_payload,
    get_market_impact,
    get_sitroom_refresh_status,
    get_theater_detail,
    get_theater_summaries,
    invalidate_sitroom_intel_caches,
    start_sitroom_refresh,
    toggle_rss_feed,
)
from .models import (
    AcledConfigRequest,
    AcledConfigResponse,
    AcledMapPointsResponse,
    AcledSyncRequest,
    AcledSyncResponse,
    AcledUploadResponse,
    CaseAiBrief,
    CaseCreate,
    CaseDetailResponse,
    CaseItemCreate,
    CaseItemRecord,
    CaseItemUpdate,
    CaseSummary,
    CaseSynthesizeRequest,
    CaseUpdate,
    ClusterBriefRequest,
    ClusterBriefResponse,
    ConvergenceResponse,
    CustomTheaterCreate,
    CustomTheaterItem,
    DirectiveAnalyzeRequest,
    DirectiveDossierResponse,
    DomesticOverviewResponse,
    FederalRegisterResponse,
    FlashpointsResponse,
    GlobalBriefResponse,
    GlobalBriefStatusResponse,
    InternetOutagesResponse,
    LocalOsintTriageResponse,
    LocalOsintTriageStatusResponse,
    LocalSafetyWatchConfigRequest,
    LocalSafetyWatchResponse,
    MapResponse,
    MarketImpactResponse,
    MilAirResponse,
    NewsResponse,
    PhysicalHazardsResponse,
    PredictionMarketsResponse,
    RssFeedCreate,
    RssFeedItem,
    RssFeedToggle,
    SitRepResponse,
    SitRoomRefreshStatusResponse,
    SymbolGeoExposureResponse,
    TelemetryPulseResponse,
    TheaterDetailResponse,
    TheaterSummary,
    ThreatCrossCheckOverviewResponse,
    ThreatCrossCheckResponse,
    TravelAdvisoryResponse,
    VideoAnalysisResponse,
    VideoAnalyzeRequest,
    WatchAlertsResponse,
    WatchRuleCreate,
    WatchRuleItem,
    WatchRuleToggle,
    YouTubeChannelCreate,
    YouTubeChannelItem,
    YouTubeFeedResponse,
)
from .polymarket import get_polymarket_payload
from .theaters import create_custom_theater, delete_custom_theater, get_theater_map
from .youtube_feed import (
    add_sitroom_channel,
    delete_sitroom_channel,
    get_sitroom_youtube_feed,
    list_sitroom_channels,
)

router = APIRouter(prefix="/api/sitroom", tags=["sitroom"])


def _has_gemini(conn) -> bool:
    try:
        return bool(require_gemini_key(conn))
    except Exception:
        return False


@router.get("/map", response_model=MapResponse)
def read_map(
    theater: str = Query("global"),
    window: str = Query("72h"),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        return get_map_payload(conn, theater=theater, window=window, force=force)
    finally:
        conn.close()


@router.get("/theaters", response_model=List[TheaterSummary])
def read_theaters(force: bool = Query(False)):
    conn = get_connection()
    try:
        return get_theater_summaries(conn, force=force)
    finally:
        conn.close()


@router.post("/theaters/custom", response_model=CustomTheaterItem)
def create_custom_theater_endpoint(payload: CustomTheaterCreate):
    conn = get_connection()
    try:
        created = create_custom_theater(
            conn,
            name=payload.name,
            short_name=payload.short_name,
            description=payload.description,
            center_lat=payload.center_lat,
            center_lng=payload.center_lng,
            zoom=payload.zoom,
            keywords=payload.keywords,
            gdelt_query=payload.gdelt_query,
            market_channels=payload.market_channels,
            theater_id=payload.theater_id,
        )
        invalidate_sitroom_intel_caches()
        return created
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.delete("/theaters/custom/{theater_id}")
def delete_custom_theater_endpoint(theater_id: str):
    conn = get_connection()
    try:
        if not delete_custom_theater(conn, theater_id):
            raise HTTPException(status_code=404, detail=f"Custom theater '{theater_id}' not found.")
        invalidate_sitroom_intel_caches()
        return {"deleted": True, "id": theater_id}
    finally:
        conn.close()


@router.get("/theaters/{theater_id}", response_model=TheaterDetailResponse)
def read_theater_detail(theater_id: str, force: bool = Query(False)):
    conn = get_connection()
    try:
        if theater_id not in get_theater_map(conn):
            raise HTTPException(status_code=404, detail=f"Theater '{theater_id}' not found.")
        detail = get_theater_detail(conn, theater_id, force=force)
        detail["prediction_markets"] = get_polymarket_payload(
            conn, theater=theater_id, limit=8, force=False
        )["markets"]
        detail["sitrep"] = get_cached_sitrep(conn, theater_id)
        detail["has_gemini_key"] = _has_gemini(conn)
        try:
            detail["wire_syntheses"] = get_cached_wire_syntheses(
                conn,
                theater=None if theater_id == "global" else theater_id,
                max_age_hours=72,
                limit=6,
            )
        except Exception:
            detail["wire_syntheses"] = []
        try:
            mkt = get_market_impact(conn, force=False)
            alpha_locked = bool(mkt.get("alpha_locked"))
            detail["alpha_locked"] = alpha_locked
            if not alpha_locked:
                detail["exposed_holdings"] = [
                    h
                    for h in (mkt.get("portfolio_exposures") or [])
                    if theater_id == "global" or theater_id in (h.get("theaters") or [])
                ][:8]
            else:
                detail["exposed_holdings"] = []
        except Exception:
            detail["exposed_holdings"] = []
            detail["alpha_locked"] = False
        return detail
    finally:
        conn.close()


@router.get("/threat-crosscheck", response_model=ThreatCrossCheckResponse)
def read_threat_crosscheck(
    theater: str = Query("global"),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        if theater not in get_theater_map(conn):
            raise HTTPException(status_code=404, detail=f"Theater '{theater}' not found.")
        return get_threat_crosscheck(conn, theater=theater, force=force)
    finally:
        conn.close()


@router.get("/threat-crosscheck/overview", response_model=ThreatCrossCheckOverviewResponse)
def read_threat_crosscheck_overview(force: bool = Query(False)):
    conn = get_connection()
    try:
        return get_all_theaters_crosscheck(conn, force=force)
    finally:
        conn.close()


@router.get("/exposure/{symbol}", response_model=SymbolGeoExposureResponse)
def read_symbol_geopolitical_exposure(symbol: str):
    conn = get_connection()
    try:
        return get_symbol_geopolitical_exposure(conn, symbol)
    finally:
        conn.close()


@router.get("/travel-advisory", response_model=TravelAdvisoryResponse)
def read_destination_travel_advisory(destination: str = Query(..., min_length=1)):
    conn = get_connection()
    try:
        return get_destination_travel_advisory(conn, destination)
    finally:
        conn.close()


@router.post("/theaters/{theater_id}/sitrep", response_model=SitRepResponse)
def create_theater_sitrep(
    theater_id: str,
    force: bool = Query(False),
    local_only: bool = Query(False),
):
    conn = get_connection()
    try:
        if theater_id not in get_theater_map(conn):
            raise HTTPException(status_code=404, detail=f"Theater '{theater_id}' not found.")
        return generate_theater_sitrep(conn, theater_id, force=force, local_only=local_only)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/flashpoints", response_model=FlashpointsResponse)
def read_flashpoints(force: bool = Query(False)):
    conn = get_connection()
    try:
        return get_flashpoints_radar(conn, force=force)
    finally:
        conn.close()


@router.get("/market-impact", response_model=MarketImpactResponse)
def read_market_impact(force: bool = Query(False)):
    conn = get_connection()
    try:
        return get_market_impact(conn, force=force)
    finally:
        conn.close()


@router.get("/prediction-markets", response_model=PredictionMarketsResponse)
def read_prediction_markets(
    theater: str = Query("all"),
    limit: int = Query(24, ge=1, le=60),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        return get_polymarket_payload(conn, theater=theater, limit=limit, force=force)
    finally:
        conn.close()


@router.get("/news", response_model=NewsResponse)
def read_news(
    theater: str = Query("all"),
    category: str = Query("all"),
    q: str = Query(""),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        articles, feeds, _ = fetch_osint_news(
            conn,
            theater=theater,
            category=category,
            q=q,
            force=force,
        )
        briefs_map = {}
        try:
            for wb in get_cached_wire_syntheses(
                conn,
                theater=None if theater in ("all", "global", "") else theater,
                max_age_hours=72,
                limit=40,
            ):
                ck = str(wb.get("cluster_key") or "").strip()
                if ck:
                    briefs_map[ck] = wb
        except Exception:
            briefs_map = {}
        return {
            "articles": articles[:80],
            "feeds": feeds,
            "total": len(articles),
            "cluster_briefs": briefs_map,
            "updated_at": _get_rss_updated_at(conn) or datetime.now(timezone.utc).isoformat(),
        }
    finally:
        conn.close()


@router.post("/refresh", response_model=SitRoomRefreshStatusResponse)
def trigger_sitroom_refresh(
    include_gdelt: bool = Query(False),
    include_market: bool = Query(True),
):
    start_sitroom_refresh(include_gdelt=include_gdelt, include_market=include_market)
    conn = get_connection()
    try:
        return get_sitroom_refresh_status(conn)
    finally:
        conn.close()


@router.get("/refresh-status", response_model=SitRoomRefreshStatusResponse)
def read_sitroom_refresh_status():
    conn = get_connection()
    try:
        return get_sitroom_refresh_status(conn)
    finally:
        conn.close()


@router.get("/rss-feeds", response_model=List[RssFeedItem])
def read_rss_feeds():
    from .intel import list_rss_feeds

    conn = get_connection()
    try:
        return list_rss_feeds(conn)
    finally:
        conn.close()


@router.get("/rss-feeds/opml")
def export_rss_feeds_opml():
    from collections import defaultdict
    from xml.sax.saxutils import quoteattr

    from fastapi.responses import Response

    from .intel import list_rss_feeds

    conn = get_connection()
    try:
        feeds = list_rss_feeds(conn)
    finally:
        conn.close()

    by_theater = defaultdict(list)
    for f in feeds:
        th = str(f.get("theater") or "global").strip() or "global"
        by_theater[th].append(f)

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<opml version="2.0">',
        "  <head>",
        "    <title>Briefcase OSINT RSS Feeds</title>",
        f"    <dateCreated>{datetime.now(timezone.utc).strftime('%a, %d %b %Y %H:%M:%S GMT')}</dateCreated>",
        "  </head>",
        "  <body>",
    ]
    for th in sorted(by_theater.keys()):
        lines.append(f"    <outline text={quoteattr(th)} title={quoteattr(th)}>")
        for f in by_theater[th]:
            name = str(f.get("name") or f.get("url") or "Feed")
            url = str(f.get("url") or "")
            cat = str(f.get("category") or "wire")
            lines.append(
                f"      <outline type=\"rss\" text={quoteattr(name)} title={quoteattr(name)} "
                f"xmlUrl={quoteattr(url)} category={quoteattr(cat)} />"
            )
        lines.append("    </outline>")
    lines.extend(["  </body>", "</opml>"])
    return Response(
        content="\n".join(lines) + "\n",
        media_type="application/xml; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="briefcase-feeds.opml"'},
    )


@router.post("/rss-feeds/import-opml")
def import_rss_feeds_opml(payload: dict):
    import xml.etree.ElementTree as ET

    from .intel import list_rss_feeds

    raw_xml = str((payload or {}).get("opml_xml") or "")
    default_theater = str((payload or {}).get("default_theater") or "global").strip() or "global"
    if not raw_xml.strip():
        raise HTTPException(status_code=400, detail="OPML XML payload is required.")
    if len(raw_xml.encode("utf-8")) > 512 * 1024:
        raise HTTPException(status_code=413, detail="OPML payload exceeds 512 KB limit.")
    low_xml = raw_xml.lower()
    if "<!doctype" in low_xml or "<!entity" in low_xml:
        raise HTTPException(status_code=400, detail="Unsafe XML DTD/entity declarations are not allowed.")
    try:
        root = ET.fromstring(raw_xml)
    except ET.ParseError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid OPML XML: {exc}") from exc

    body = root.find("body")
    search_root = body if body is not None else root
    theater_map_keys = set()

    conn = get_connection()
    added = 0
    skipped = 0
    rejected = 0
    errors: List[str] = []
    try:
        theater_map_keys = set(get_theater_map(conn).keys())
        existing_urls = {str(f.get("url") or "").strip().lower() for f in list_rss_feeds(conn)}
        candidates: List[tuple[str, str, str, str]] = []

        def _walk(node, inherited_theater: str) -> None:
            for child in list(node):
                tag = child.tag.split("}")[-1].lower()
                if tag != "outline":
                    continue
                xml_url = (child.attrib.get("xmlUrl") or child.attrib.get("xmlurl") or "").strip()
                label = (
                    child.attrib.get("title")
                    or child.attrib.get("text")
                    or ""
                ).strip()
                if xml_url:
                    th = inherited_theater if inherited_theater in theater_map_keys else (
                        default_theater if default_theater in theater_map_keys else "global"
                    )
                    cat = (child.attrib.get("category") or "osint").strip().lower() or "osint"
                    candidates.append((label or xml_url[:60], xml_url, th, cat))
                else:
                    next_th = label.lower() if label.lower() in theater_map_keys else inherited_theater
                    _walk(child, next_th)

        _walk(search_root, default_theater if default_theater in theater_map_keys else "global")

        for name, url, th, cat in candidates[:100]:
            if url.lower() in existing_urls:
                skipped += 1
                continue
            try:
                add_rss_feed(conn, name=name[:120], url=url, theater=th, category=cat)
                existing_urls.add(url.lower())
                added += 1
            except Exception as exc:
                msg = str(exc)
                if "already exists" in msg.lower() or "unique" in msg.lower():
                    skipped += 1
                else:
                    rejected += 1
                    if len(errors) < 10:
                        errors.append(f"{url}: {msg}")
        if added > 0:
            invalidate_sitroom_intel_caches()
        return {"added": added, "skipped": skipped, "rejected": rejected, "errors": errors}
    finally:
        conn.close()


@router.post("/rss-feeds", response_model=RssFeedItem)
def create_rss_feed(payload: RssFeedCreate):
    conn = get_connection()
    try:
        return add_rss_feed(conn, payload.name, payload.url, payload.theater, payload.category)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.patch("/rss-feeds/{feed_id}", response_model=RssFeedItem)
def update_rss_feed(feed_id: int, payload: RssFeedToggle):
    conn = get_connection()
    try:
        updated = toggle_rss_feed(conn, feed_id, payload.enabled)
        if not updated:
            raise HTTPException(status_code=404, detail="RSS feed not found.")
        return updated
    finally:
        conn.close()


@router.delete("/rss-feeds/{feed_id}")
def remove_rss_feed(feed_id: int):
    conn = get_connection()
    try:
        if not delete_rss_feed(conn, feed_id):
            raise HTTPException(status_code=404, detail="RSS feed not found.")
        return {"deleted": True, "id": feed_id}
    finally:
        conn.close()


@router.get("/youtube", response_model=YouTubeFeedResponse)
def read_youtube_feed(
    theater: str = Query("all"),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        return get_sitroom_youtube_feed(conn, theater=theater, force=force)
    finally:
        conn.close()


@router.get("/youtube/channels", response_model=List[YouTubeChannelItem])
def read_youtube_channels():
    conn = get_connection()
    try:
        return list_sitroom_channels(conn)
    finally:
        conn.close()


@router.post("/youtube/channels", response_model=YouTubeChannelItem)
def create_youtube_channel(payload: YouTubeChannelCreate):
    conn = get_connection()
    try:
        return add_sitroom_channel(conn, payload.query, focus=payload.focus)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.delete("/youtube/channels/{channel_id}")
def remove_youtube_channel(channel_id: str):
    conn = get_connection()
    try:
        if not delete_sitroom_channel(conn, channel_id):
            raise HTTPException(status_code=404, detail="YouTube channel not found.")
        return {"deleted": True, "channel_id": channel_id}
    finally:
        conn.close()


@router.post("/youtube/analyze", response_model=VideoAnalysisResponse)
def create_video_analysis(payload: VideoAnalyzeRequest):
    conn = get_connection()
    try:
        return analyze_sitroom_video(
            conn,
            payload.url_or_id,
            title=payload.title,
            channel_name=payload.channel_name,
            force=payload.force,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/global-brief", response_model=GlobalBriefStatusResponse)
def read_global_brief():
    conn = get_connection()
    try:
        return {
            "brief": get_cached_global_brief(conn),
            "has_gemini_key": _has_gemini(conn),
        }
    finally:
        conn.close()


@router.post("/global-brief", response_model=GlobalBriefResponse)
def create_global_brief(
    force: bool = Query(False),
    local_only: bool = Query(False),
):
    conn = get_connection()
    try:
        return generate_global_brief(conn, force=force, local_only=local_only)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/global-brief/update", response_model=GlobalBriefResponse)
def update_global_brief(local_only: bool = Query(False)):
    conn = get_connection()
    try:
        return augment_global_brief(conn, local_only=local_only)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/watches", response_model=WatchAlertsResponse)
def read_watch_alerts(force: bool = Query(False)):
    conn = get_connection()
    try:
        articles, _, _ = fetch_osint_news(conn, theater="all", category="all", q="", force=force)
        return evaluate_watch_alerts(conn, articles)
    finally:
        conn.close()


@router.post("/watches", response_model=WatchRuleItem)
def create_watch_rule(payload: WatchRuleCreate):
    conn = get_connection()
    try:
        return add_watch_rule(conn, payload.keyword, theater=payload.theater, min_severity=payload.min_severity)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.patch("/watches/{rule_id}", response_model=WatchRuleItem)
def update_watch_rule(rule_id: int, payload: WatchRuleToggle):
    conn = get_connection()
    try:
        updated = toggle_watch_rule(conn, rule_id, payload.enabled)
        if not updated:
            raise HTTPException(status_code=404, detail="Watch rule not found.")
        return updated
    finally:
        conn.close()


@router.delete("/watches/{rule_id}")
def remove_watch_rule(rule_id: int):
    conn = get_connection()
    try:
        if not delete_watch_rule(conn, rule_id):
            raise HTTPException(status_code=404, detail="Watch rule not found.")
        return {"deleted": True, "id": rule_id}
    finally:
        conn.close()


@router.get("/local-triage", response_model=LocalOsintTriageStatusResponse)
def read_local_osint_triage():
    conn = get_connection()
    try:
        return {"triage": get_cached_osint_triage(conn)}
    finally:
        conn.close()


@router.post("/local-triage", response_model=LocalOsintTriageResponse)
def trigger_local_osint_triage(force: bool = Query(True)):
    conn = get_connection()
    try:
        return run_local_osint_triage(conn, force=force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/domestic/overview", response_model=DomesticOverviewResponse)
def read_domestic_overview(
    window: str = Query("90d"),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        return get_domestic_intel_overview(conn, window=window, force=force)
    finally:
        conn.close()


@router.post("/domestic/directives/analyze", response_model=DirectiveDossierResponse)
def analyze_domestic_directive(payload: DirectiveAnalyzeRequest):
    conn = get_connection()
    try:
        return analyze_directive_dossier(
            conn,
            title=payload.title,
            directive_id=payload.directive_id or "",
            url=payload.url or "",
            source_tier=payload.source_tier or "",
            summary=payload.summary or "",
            force=payload.force,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/domestic/acled-config", response_model=AcledConfigResponse)
def read_acled_config():
    conn = get_connection()
    try:
        return get_acled_config(conn, include_secret=False)
    finally:
        conn.close()


@router.post("/domestic/acled-config", response_model=AcledConfigResponse)
def write_acled_config(payload: AcledConfigRequest):
    conn = get_connection()
    try:
        return save_acled_config(
            conn,
            email=payload.email,
            api_key=payload.api_key,
            password=payload.password,
            regions=payload.regions,
            auto_sync_enabled=payload.auto_sync_enabled,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/acled/status", response_model=AcledConfigResponse)
def read_acled_status():
    conn = get_connection()
    try:
        return get_acled_config(conn, include_secret=False)
    finally:
        conn.close()


@router.post("/acled/sync", response_model=AcledSyncResponse)
def trigger_acled_sync(payload: Optional[AcledSyncRequest] = None):
    conn = get_connection()
    try:
        return sync_acled_aggregated(conn, regions=payload.regions if payload else None)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/acled/upload", response_model=AcledUploadResponse)
async def upload_acled_dataset(
    file: UploadFile = File(...),
    dataset_slug: str = Form("manual_upload"),
):
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(raw) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Uploaded file exceeds 50 MB limit.")
    conn = get_connection()
    try:
        return import_acled_bytes(
            conn,
            raw,
            filename=file.filename or "upload.csv",
            dataset_slug=dataset_slug or "manual_upload",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/acled/map-points", response_model=AcledMapPointsResponse)
def read_acled_map_points(
    theater: str = Query("global"),
    weeks: int = Query(4, ge=1, le=52),
):
    conn = get_connection()
    try:
        return get_acled_map_points(conn, theater=theater, weeks=weeks)
    finally:
        conn.close()


@router.get("/domestic/local-watch", response_model=LocalSafetyWatchResponse)
def read_local_safety_watch(force: bool = Query(False)):
    conn = get_connection()
    try:
        return fetch_local_safety_watch(conn, force=force)
    finally:
        conn.close()


@router.post("/domestic/local-watch/config", response_model=LocalSafetyWatchResponse)
def write_local_safety_watch_config(payload: LocalSafetyWatchConfigRequest):
    conn = get_connection()
    try:
        save_local_safety_watch_config(
            conn,
            state_code=payload.state_code,
            locations=payload.locations,
            authority_links=[lk.model_dump() for lk in (payload.authority_links or [])],
        )
        return fetch_local_safety_watch(conn, force=True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/telemetry/mil-air", response_model=MilAirResponse)
def read_telemetry_mil_air(
    theater: str = Query("global"),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        return get_mil_air(conn, theater=theater, force=force)
    finally:
        conn.close()


@router.get("/telemetry/hazards", response_model=PhysicalHazardsResponse)
def read_telemetry_hazards(
    theater: str = Query("global"),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        return get_physical_hazards(conn, theater=theater, force=force)
    finally:
        conn.close()


@router.get("/telemetry/outages", response_model=InternetOutagesResponse)
def read_telemetry_outages(
    theater: str = Query("global"),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        return get_internet_outages(conn, theater=theater, force=force)
    finally:
        conn.close()


@router.get("/telemetry/federal-register", response_model=FederalRegisterResponse)
def read_telemetry_federal_register(force: bool = Query(False)):
    conn = get_connection()
    try:
        return get_federal_register_documents(conn, force=force)
    finally:
        conn.close()


@router.get("/telemetry/pulse", response_model=TelemetryPulseResponse)
def read_telemetry_pulse(
    theater: str = Query("global"),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        return get_telemetry_pulse(conn, theater=theater, force=force)
    finally:
        conn.close()


@router.get("/convergence", response_model=ConvergenceResponse)
def read_convergence_alerts(
    theater: str = Query("global"),
):
    conn = get_connection()
    try:
        return compute_convergence_alerts(conn, theater=theater, update_baselines=True)
    finally:
        conn.close()


@router.post("/news/cluster-brief", response_model=ClusterBriefResponse)
def create_cluster_brief_endpoint(payload: ClusterBriefRequest):
    conn = get_connection()
    try:
        return synthesize_story_cluster(
            conn,
            cluster_key=payload.cluster_key,
            theater=payload.theater,
            articles=[a.model_dump() for a in payload.articles],
            force=payload.force,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/cases", response_model=List[CaseSummary])
def read_cases(status: Optional[str] = Query(default=None)):
    conn = get_connection()
    try:
        return list_cases(conn, status=status)
    finally:
        conn.close()


@router.post("/cases", response_model=CaseSummary)
def create_case_endpoint(payload: CaseCreate):
    conn = get_connection()
    try:
        return create_case(
            conn,
            title=payload.title,
            theater=payload.theater,
            summary=payload.summary,
            notes=payload.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/cases/{case_id}", response_model=CaseDetailResponse)
def read_case_detail(case_id: int):
    conn = get_connection()
    try:
        detail = get_case_detail(conn, case_id)
        if detail is None:
            raise HTTPException(status_code=404, detail=f"Case #{case_id} not found")
        return detail
    finally:
        conn.close()


@router.patch("/cases/{case_id}", response_model=CaseSummary)
def update_case_endpoint(case_id: int, payload: CaseUpdate):
    conn = get_connection()
    try:
        updated = update_case(conn, case_id, payload.model_dump(exclude_unset=True))
        if updated is None:
            raise HTTPException(status_code=404, detail=f"Case #{case_id} not found")
        return updated
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.delete("/cases/{case_id}")
def delete_case_endpoint(case_id: int):
    conn = get_connection()
    try:
        if not delete_case(conn, case_id):
            raise HTTPException(status_code=404, detail=f"Case #{case_id} not found")
        return {"deleted": case_id}
    finally:
        conn.close()


@router.post("/cases/{case_id}/items", response_model=CaseItemRecord)
def add_case_item_endpoint(case_id: int, payload: CaseItemCreate):
    conn = get_connection()
    try:
        return add_case_item(conn, case_id, payload.model_dump())
    except ValueError as exc:
        msg = str(exc)
        code = 404 if "not found" in msg.lower() else 400
        raise HTTPException(status_code=code, detail=msg) from exc
    finally:
        conn.close()


@router.patch("/cases/{case_id}/items/{item_id}", response_model=CaseItemRecord)
def update_case_item_endpoint(case_id: int, item_id: int, payload: CaseItemUpdate):
    conn = get_connection()
    try:
        updated = update_case_item(conn, case_id, item_id, payload.analyst_note)
        if updated is None:
            raise HTTPException(status_code=404, detail=f"Case item #{item_id} not found")
        return updated
    finally:
        conn.close()


@router.delete("/cases/{case_id}/items/{item_id}")
def delete_case_item_endpoint(case_id: int, item_id: int):
    conn = get_connection()
    try:
        if not delete_case_item(conn, case_id, item_id):
            raise HTTPException(status_code=404, detail=f"Case item #{item_id} not found")
        return {"deleted": item_id}
    finally:
        conn.close()


@router.post("/cases/{case_id}/synthesize", response_model=CaseAiBrief)
def synthesize_case_endpoint(case_id: int, payload: CaseSynthesizeRequest = CaseSynthesizeRequest()):
    conn = get_connection()
    try:
        brief = synthesize_case_dossier(conn, case_id, force=payload.force)
        if brief is None:
            raise HTTPException(status_code=404, detail=f"Case #{case_id} not found")
        return brief
    finally:
        conn.close()
