from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from starlette.concurrency import run_in_threadpool

from ...core.database import get_connection

MAX_UPLOAD_BYTES = 15 * 1024 * 1024
from .ai_scouting import generate_player_scout, get_cached_player_scout
from .importer import import_fangraphs_csv
from .media import (
    add_baseball_youtube_channel,
    add_news_feed,
    analyze_baseball_youtube_video,
    delete_baseball_youtube_channel,
    delete_news_feed,
    generate_baseball_news_digest,
    get_baseball_news,
    get_baseball_youtube_feed,
    get_cached_local_player_badges,
    get_player_news,
    list_news_feeds,
    run_local_player_badge_tagger,
)
from .mlb_sync import sync_mlb_and_statcast, sync_spring_training_stats
from .rosters import compute_depth_charts, get_park_factor, import_roster_resource, is_il_status, sync_mlb_rosters
from .models import (
    BaseballNewsArticle,
    BaseballNewsDigestResponse,
    BaseballNewsFeedCreateRequest,
    BaseballNewsFeedItem,
    BaseballNewsResponse,
    BaseballYouTubeAnalysis,
    BaseballYouTubeAnalyzeRequest,
    BaseballYouTubeChannel,
    BaseballYouTubeChannelCreateRequest,
    BaseballYouTubeFeedResponse,
    BreakoutRadarResponse,
    ConsensusSummaryResponse,
    DepthChartsResponse,
    DraftBoardResponse,
    DraftClockUpdate,
    DraftCreateRequest,
    DraftSummaryModel,
    DraftUpdateMetaRequest,
    DraftUpdateRequest,
    FanGraphsImportResponse,
    ImportLogItem,
    LeagueSettingsModel,
    LeagueSettingsUpdate,
    LocalPlayerBadgesResponse,
    MlbSyncRequest,
    MlbSyncResponse,
    PlayerAiScoutResponse,
    PlayerDetailResponse,
    PlayerRaterResponse,
    PortfolioExposureResponse,
    PresetApplyRequest,
    RosterResourceImportResponse,
    RosterSyncResponse,
    ScratchPadReorderRequest,
    ScratchPadResponse,
    SpringSyncResponse,
)
from .schema import (
    LEAGUE_PRESETS,
    create_draft,
    delete_draft,
    get_league_settings,
    list_drafts,
    resolve_draft,
    save_league_settings,
    update_draft,
)
from .valuation import (
    _load_adp_delta_map,
    _load_exposure_map,
    compute_breakout_radar,
    compute_consensus_summary,
    compute_draft_board,
    compute_portfolio_exposure,
    compute_roto_valuations,
    compute_scratchpad,
)

router = APIRouter(prefix="/api/baseball", tags=["baseball"])


def _resolve_draft_or_404(conn, draft_id: Optional[int]) -> Dict[str, Any]:
    try:
        return resolve_draft(conn, draft_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/drafts", response_model=List[DraftSummaryModel])
def get_drafts():
    conn = get_connection()
    try:
        return [DraftSummaryModel(**d) for d in list_drafts(conn)]
    finally:
        conn.close()


@router.post("/drafts", response_model=DraftSummaryModel)
def create_new_draft(payload: DraftCreateRequest):
    conn = get_connection()
    try:
        created = create_draft(conn, payload.model_dump())
        return DraftSummaryModel(**created)
    finally:
        conn.close()


@router.put("/drafts/{draft_id}", response_model=DraftSummaryModel)
def update_draft_meta(draft_id: int, payload: DraftUpdateMetaRequest):
    conn = get_connection()
    try:
        updated = update_draft(conn, draft_id, payload.model_dump(exclude_unset=True))
        return DraftSummaryModel(**updated)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.delete("/drafts/{draft_id}")
def remove_draft(draft_id: int):
    conn = get_connection()
    try:
        delete_draft(conn, draft_id)
        return {"deleted_draft_id": draft_id}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/portfolio/exposure", response_model=PortfolioExposureResponse)
def get_portfolio_exposure(
    source: str = Query("consensus"),
    include_archived: bool = Query(False),
):
    conn = get_connection()
    try:
        return PortfolioExposureResponse(
            **compute_portfolio_exposure(conn, source=source, include_archived=include_archived)
        )
    finally:
        conn.close()


@router.get("/settings", response_model=LeagueSettingsModel)
def read_league_settings():
    conn = get_connection()
    try:
        return LeagueSettingsModel(**get_league_settings(conn))
    finally:
        conn.close()


@router.put("/settings", response_model=LeagueSettingsModel)
def update_league_settings(payload: LeagueSettingsUpdate):
    conn = get_connection()
    try:
        saved = save_league_settings(conn, payload.model_dump(exclude_none=True))
        return LeagueSettingsModel(**saved)
    finally:
        conn.close()


@router.post("/settings/preset", response_model=LeagueSettingsModel)
def apply_league_preset(payload: PresetApplyRequest):
    preset = LEAGUE_PRESETS.get(payload.preset_id)
    if not preset:
        raise HTTPException(status_code=404, detail=f"Unknown league preset: {payload.preset_id}")
    conn = get_connection()
    try:
        saved = save_league_settings(conn, preset)
        return LeagueSettingsModel(**saved)
    finally:
        conn.close()


@router.post("/sync/mlb", response_model=MlbSyncResponse)
def sync_mlb_stats(payload: Optional[MlbSyncRequest] = None):
    conn = get_connection()
    try:
        res = sync_mlb_and_statcast(conn, season=payload.season if payload else None)
        return MlbSyncResponse(**res)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"MLB/Statcast sync failed: {exc}")
    finally:
        conn.close()


@router.post("/sync/rosters", response_model=RosterSyncResponse)
def sync_rosters_endpoint():
    conn = get_connection()
    try:
        return RosterSyncResponse(**sync_mlb_rosters(conn))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"MLB roster sync failed: {exc}")
    finally:
        conn.close()


@router.post("/sync/spring", response_model=SpringSyncResponse)
def sync_spring_endpoint(payload: Optional[MlbSyncRequest] = None):
    conn = get_connection()
    try:
        return SpringSyncResponse(
            **sync_spring_training_stats(conn, season=payload.season if payload else None)
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Spring Training sync failed: {exc}")
    finally:
        conn.close()


@router.post("/import/roster-resource", response_model=RosterResourceImportResponse)
async def upload_roster_resource(
    file: Optional[UploadFile] = File(None),
    pasted_text: Optional[str] = Form(None),
    team: Optional[str] = Form(None),
):
    raw_text = (pasted_text or "").strip()
    filename = "pasted_rosterresource.txt"
    if file is not None:
        raw_bytes = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(raw_bytes) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Uploaded file exceeds 15 MB limit.")
        if raw_bytes:
            raw_text = raw_bytes.decode("utf-8-sig", errors="replace")
            filename = file.filename or "rosterresource.csv"
    if not raw_text:
        raise HTTPException(status_code=400, detail="Provide a RosterResource CSV/TSV file or pasted text.")

    def _run():
        conn = get_connection()
        try:
            res = import_roster_resource(
                conn,
                raw_text=raw_text,
                filename=filename,
                team_override=team,
            )
            return RosterResourceImportResponse(**res)
        finally:
            conn.close()

    try:
        return await run_in_threadpool(_run)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/depth-charts", response_model=DepthChartsResponse)
def get_depth_charts(
    source: str = Query("consensus"),
    draft_id: Optional[int] = Query(None),
    team: Optional[str] = Query(None),
):
    conn = get_connection()
    try:
        return DepthChartsResponse(
            **compute_depth_charts(conn, source=source, draft_id=draft_id, team_filter=team)
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/import/fangraphs", response_model=FanGraphsImportResponse)
async def upload_fangraphs_csv(
    file: UploadFile = File(...),
    system_name: str = Form("ATC"),
    season: int = Form(2027),
    import_kind: str = Form("projection"),
    player_type: Optional[str] = Form(None),
):
    raw_bytes = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Uploaded CSV exceeds 15 MB limit.")
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded CSV file is empty.")
    filename = file.filename or "fangraphs.csv"

    def _run():
        conn = get_connection()
        try:
            res = import_fangraphs_csv(
                conn,
                csv_bytes=raw_bytes,
                filename=filename,
                system_name=system_name,
                season=season,
                import_kind=import_kind,
                player_type_override=player_type,
            )
            return FanGraphsImportResponse(**res)
        finally:
            conn.close()

    try:
        return await run_in_threadpool(_run)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/imports", response_model=List[ImportLogItem])
def list_imports():
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM baseball_imports ORDER BY id DESC LIMIT 40"
        ).fetchall()
        return [ImportLogItem(**dict(r)) for r in rows]
    finally:
        conn.close()


@router.delete("/projections/{system_name}")
def delete_projection_system(system_name: str):
    conn = get_connection()
    try:
        cur = conn.execute(
            "DELETE FROM baseball_projections WHERE system_name = ?",
            (system_name,),
        )
        cfg = get_league_settings(conn)
        weights = dict(cfg.get("consensus_weights") or {})
        if system_name in weights:
            del weights[system_name]
            save_league_settings(conn, {"consensus_weights": weights})
        conn.commit()
        return {"deleted_system": system_name, "deleted_rows": cur.rowcount}
    finally:
        conn.close()


@router.get("/rater", response_model=PlayerRaterResponse)
def get_player_rater(
    source: str = Query("consensus"),
    draft_id: Optional[int] = Query(None),
    pos_type: str = Query("all"),
    pos: str = Query("ALL"),
    team: str = Query("ALL"),
    hide_drafted: bool = Query(False),
    hide_il: bool = Query(False),
    role: str = Query("all"),
    tag: str = Query("ALL"),
    radar: str = Query("all"),
    q: str = Query(""),
    limit: int = Query(300, ge=10, le=1500),
):
    conn = get_connection()
    try:
        try:
            data = compute_roto_valuations(conn, source=source, draft_id=draft_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        players = data["players"]

        pt = pos_type.lower().strip()
        if pt in ("bat", "batter", "batters"):
            players = [p for p in players if p["player_type"] == "batter"]
        elif pt in ("pit", "pitcher", "pitchers"):
            players = [p for p in players if p["player_type"] == "pitcher"]

        pos_clean = pos.upper().strip()
        if pos_clean and pos_clean != "ALL":
            if pos_clean == "MI":
                players = [p for p in players if any(x in ("2B", "SS", "MI") for x in p["positions"].upper().split("/"))]
            elif pos_clean == "CI":
                players = [p for p in players if any(x in ("1B", "3B", "CI") for x in p["positions"].upper().split("/"))]
            elif pos_clean == "IF":
                players = [p for p in players if any(x in ("1B", "2B", "3B", "SS", "MI", "CI") for x in p["positions"].upper().split("/"))]
            else:
                players = [p for p in players if pos_clean in [x.strip() for x in p["positions"].upper().split("/")]]

        team_clean = team.upper().strip()
        if team_clean and team_clean != "ALL":
            players = [p for p in players if p["team"].upper() == team_clean]

        if hide_drafted:
            players = [p for p in players if p["draft_status"] == "available"]

        if hide_il:
            players = [p for p in players if not is_il_status(p.get("roster_status"))]

        role_clean = role.lower().strip()
        if role_clean == "closer":
            players = [p for p in players if (p.get("derived_role") or "") in ("CL", "COMM")]
        elif role_clean == "sp":
            players = [p for p in players if (p.get("derived_role") or "").startswith("SP")]
        elif role_clean == "starter":
            players = [
                p
                for p in players
                if (p.get("derived_role") or "") == "START" or (p.get("derived_role") or "").startswith("#")
            ]
        elif role_clean == "platoon":
            players = [p for p in players if (p.get("derived_role") or "") == "PLAT"]
        elif role_clean == "il":
            players = [p for p in players if is_il_status(p.get("roster_status"))]
        elif role_clean == "minors":
            players = [
                p
                for p in players
                if (p.get("roster_status") or "").upper() in ("MIN", "NRI") or p.get("on_40_man") is False
            ]

        tag_clean = tag.lower().strip()
        if tag_clean and tag_clean != "all":
            players = [p for p in players if (p["tag"] or "").lower() == tag_clean]

        radar_clean = radar.lower().strip()
        if radar_clean == "buy_low":
            players = [p for p in players if p.get("breakout_signal") == "Buy Low"]
        elif radar_clean == "sell_high":
            players = [p for p in players if p.get("breakout_signal") == "Sell High"]
        elif radar_clean in ("skill_jump", "unlucky", "tools_stuff", "deep_stash"):
            players = [
                p
                for p in players
                if radar_clean in (p.get("breakout_archetypes") or [])
                and (p.get("breakout_score") or 0) > 0
            ]

        q_clean = q.strip().lower()
        if q_clean:
            players = [
                p
                for p in players
                if q_clean in p["name"].lower()
                or q_clean in p["team"].lower()
                or q_clean in p["positions"].lower()
            ]

        total_filtered = len(players)
        return PlayerRaterResponse(
            draft_id=data["draft_id"],
            draft_name=data["draft_name"],
            source=data["source"],
            projection_season=data["projection_season"],
            available_sources=data["available_sources"],
            available_teams=data["available_teams"],
            hitting_categories=data["hitting_categories"],
            pitching_categories=data["pitching_categories"],
            total_count=total_filtered,
            drafted_count=data["drafted_count"],
            my_team_count=data["my_team_count"],
            players=players[:limit],
            positional_scarcity=data.get("positional_scarcity") or [],
        )
    finally:
        conn.close()


def _build_player_detail(
    conn,
    player_id: int,
    valuations: Dict[str, Any],
    draft: Dict[str, Any],
) -> PlayerDetailResponse:
    player_row = next((p for p in valuations["players"] if p["player_id"] == player_id), None)
    if not player_row:
        p_db = conn.execute("SELECT * FROM baseball_players WHERE id = ?", (player_id,)).fetchone()
        if not p_db:
            raise HTTPException(status_code=404, detail="Player not found.")
        pk_state = conn.execute(
            "SELECT * FROM baseball_draft_picks WHERE draft_id = ? AND player_id = ?",
            (draft["id"], player_id),
        ).fetchone()
        d_state = conn.execute("SELECT * FROM baseball_draft_state WHERE player_id = ?", (player_id,)).fetchone()
        exp_total, exp_map = _load_exposure_map(conn, include_archived=False)
        exp = exp_map.get(player_id)
        adp_delta_map = _load_adp_delta_map(conn)
        raw_adp = p_db["adp"]
        clean_adp = float(raw_adp) if (raw_adp is not None and 0 < float(raw_adp) < 900) else None
        player_row = {
            "player_id": int(p_db["id"]),
            "mlbam_id": p_db["mlbam_id"],
            "fangraphs_id": p_db["fangraphs_id"],
            "name": p_db["name"],
            "team": p_db["team"],
            "positions": p_db["positions"],
            "primary_pos": p_db["primary_pos"],
            "player_type": p_db["player_type"],
            "age": p_db["age"],
            "adp": clean_adp,
            "adp_delta": (adp_delta_map.get(player_id) or {}).get("adp_delta"),
            "park_factor": get_park_factor(p_db["team"]),
            "overall_rank": 0,
            "pos_rank": 0,
            "dollars": 0.0,
            "total_z": 0.0,
            "var_z": 0.0,
            "stats": {},
            "z_by_cat": {},
            "m_by_cat": {},
            "statcast": {},
            "draft_status": pk_state["status"] if pk_state else "available",
            "drafted_price": pk_state["drafted_price"] if pk_state else None,
            "drafted_round": pk_state["drafted_round"] if pk_state else None,
            "drafted_pick": pk_state["drafted_pick"] if pk_state else None,
            "queue_order": d_state["queue_order"] if d_state else None,
            "roster_slot": pk_state["roster_slot"] if pk_state else "",
            "tag": d_state["tag"] if d_state else "",
            "notes": d_state["notes"] if d_state else "",
            "exposure_count": exp["count"] if exp else 0,
            "exposure_total_drafts": exp_total,
            "exposure_pct": exp["pct"] if exp else 0.0,
            "owned_draft_names": list(exp["draft_names"]) if exp else [],
            "roster_status": p_db["roster_status"] if "roster_status" in p_db.keys() else "",
            "roster_status_desc": p_db["roster_status_desc"] if "roster_status_desc" in p_db.keys() else "",
            "on_40_man": (bool(p_db["on_40_man"]) if "on_40_man" in p_db.keys() and p_db["on_40_man"] is not None else None),
            "depth_pos": p_db["depth_pos"] if "depth_pos" in p_db.keys() else "",
            "depth_order": p_db["depth_order"] if "depth_order" in p_db.keys() else None,
            "lineup_slot": p_db["lineup_slot"] if "lineup_slot" in p_db.keys() else None,
            "derived_role": p_db["role_tag"] if "role_tag" in p_db.keys() else "",
            "platoon_note": p_db["platoon_note"] if "platoon_note" in p_db.keys() else "",
            "roster_source": p_db["roster_source"] if "roster_source" in p_db.keys() else "",
        }

    season_row = conn.execute(
        "SELECT * FROM baseball_season_stats WHERE player_id = ? ORDER BY season DESC LIMIT 1",
        (player_id,),
    ).fetchone()
    spring_row = conn.execute(
        "SELECT * FROM baseball_spring_stats WHERE player_id = ? ORDER BY season DESC LIMIT 1",
        (player_id,),
    ).fetchone()
    proj_rows = conn.execute(
        "SELECT * FROM baseball_projections WHERE player_id = ? ORDER BY season DESC, system_name ASC",
        (player_id,),
    ).fetchall()

    projections = [
        {
            "system_name": r["system_name"],
            "season": int(r["season"]),
            "player_type": r["player_type"],
            "stats": dict(r),
        }
        for r in proj_rows
    ]
    cached_ai = get_cached_player_scout(conn, player_id)

    return PlayerDetailResponse(
        player=player_row,
        season_stats=dict(season_row) if season_row else None,
        season_year=int(season_row["season"]) if season_row else None,
        spring_stats=dict(spring_row) if spring_row else None,
        spring_year=int(spring_row["season"]) if spring_row else None,
        projections=projections,
        ai_scout=PlayerAiScoutResponse(**cached_ai) if cached_ai else None,
    )


@router.get("/players/{player_id}", response_model=PlayerDetailResponse)
def get_player_detail(player_id: int, source: str = Query("consensus"), draft_id: Optional[int] = Query(None)):
    conn = get_connection()
    try:
        draft = _resolve_draft_or_404(conn, draft_id)
        valuations = compute_roto_valuations(conn, source=source, draft_id=draft["id"])
        return _build_player_detail(conn, player_id, valuations, draft)
    finally:
        conn.close()


@router.get("/compare", response_model=List[PlayerDetailResponse])
def compare_players(
    player_ids: str = Query(..., description="Comma-separated player IDs (up to 4)"),
    source: str = Query("consensus"),
    draft_id: Optional[int] = Query(None),
):
    raw_ids = []
    for tok in player_ids.split(","):
        tok = tok.strip()
        if tok.isdigit():
            pid = int(tok)
            if pid not in raw_ids:
                raw_ids.append(pid)
    if not raw_ids:
        raise HTTPException(status_code=400, detail="Provide at least one valid numeric player_id.")
    conn = get_connection()
    try:
        draft = _resolve_draft_or_404(conn, draft_id)
        valuations = compute_roto_valuations(conn, source=source, draft_id=draft["id"])
        out: List[PlayerDetailResponse] = []
        for pid in raw_ids[:4]:
            try:
                out.append(_build_player_detail(conn, pid, valuations, draft))
            except HTTPException:
                continue
        return out
    finally:
        conn.close()


@router.post("/players/{player_id}/ai-scout", response_model=PlayerAiScoutResponse)
def scout_player_ai(player_id: int, force: bool = Query(False)):
    conn = get_connection()
    try:
        res = generate_player_scout(conn, player_id, force_refresh=force)
        return PlayerAiScoutResponse(**res)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/consensus", response_model=ConsensusSummaryResponse)
def get_consensus():
    conn = get_connection()
    try:
        return ConsensusSummaryResponse(**compute_consensus_summary(conn))
    finally:
        conn.close()


@router.get("/radar", response_model=BreakoutRadarResponse)
def get_breakout_radar(
    player_type: str = Query("batter"),
    archetype: str = Query("all"),
    draft_id: Optional[int] = Query(None),
):
    pt = "pitcher" if player_type.lower().strip() in ("pit", "pitcher", "pitchers") else "batter"
    conn = get_connection()
    try:
        try:
            return BreakoutRadarResponse(
                **compute_breakout_radar(conn, player_type=pt, archetype=archetype, draft_id=draft_id)
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.get("/draft", response_model=DraftBoardResponse)
def get_draft_board(source: str = Query("consensus"), draft_id: Optional[int] = Query(None)):
    conn = get_connection()
    try:
        draft = _resolve_draft_or_404(conn, draft_id)
        return DraftBoardResponse(**compute_draft_board(conn, source=source, draft_id=draft["id"]))
    finally:
        conn.close()


@router.put("/draft/clock", response_model=DraftBoardResponse)
def update_draft_clock(
    payload: DraftClockUpdate,
    source: str = Query("consensus"),
    draft_id: Optional[int] = Query(None),
):
    conn = get_connection()
    try:
        draft = _resolve_draft_or_404(conn, draft_id)
        updates: Dict[str, Any] = {}
        if payload.draft_slot is not None:
            updates["draft_slot"] = payload.draft_slot
        if payload.current_pick is not None:
            updates["current_pick"] = payload.current_pick
        if updates:
            update_draft(conn, draft["id"], updates)
        return DraftBoardResponse(**compute_draft_board(conn, source=source, draft_id=draft["id"]))
    finally:
        conn.close()


@router.post("/draft/undo", response_model=DraftBoardResponse)
def undo_last_pick(source: str = Query("consensus"), draft_id: Optional[int] = Query(None)):
    conn = get_connection()
    try:
        draft = _resolve_draft_or_404(conn, draft_id)
        latest = conn.execute(
            """
            SELECT * FROM baseball_draft_picks
            WHERE draft_id = ? AND status IN ('my_team', 'drafted')
            ORDER BY COALESCE(draft_seq, 0) DESC, updated_at DESC
            LIMIT 1
            """,
            (draft["id"],),
        ).fetchone()
        if latest is not None:
            reverted_pick = latest["drafted_pick"]
            conn.execute(
                "DELETE FROM baseball_draft_picks WHERE draft_id = ? AND player_id = ?",
                (draft["id"], latest["player_id"]),
            )
            conn.commit()

            cur_pick = int(draft["current_pick"])
            if reverted_pick is not None and int(reverted_pick) >= 1 and cur_pick == int(reverted_pick) + 1:
                update_draft(conn, draft["id"], {"current_pick": int(reverted_pick)})
            elif cur_pick > 1 and reverted_pick is None:
                update_draft(conn, draft["id"], {"current_pick": cur_pick - 1})

        return DraftBoardResponse(**compute_draft_board(conn, source=source, draft_id=draft["id"]))
    finally:
        conn.close()


@router.post("/draft/reset", response_model=DraftBoardResponse)
def reset_draft_board(
    clear_tags: bool = Query(False),
    source: str = Query("consensus"),
    draft_id: Optional[int] = Query(None),
):
    conn = get_connection()
    try:
        draft = _resolve_draft_or_404(conn, draft_id)
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute("DELETE FROM baseball_draft_picks WHERE draft_id = ?", (draft["id"],))
        if clear_tags:
            conn.execute(
                "UPDATE baseball_draft_state SET tag = '', notes = '', queue_order = NULL, updated_at = ?",
                (now_iso,),
            )
        conn.commit()
        update_draft(conn, draft["id"], {"current_pick": 1})
        return DraftBoardResponse(**compute_draft_board(conn, source=source, draft_id=draft["id"]))
    finally:
        conn.close()


@router.put("/draft/{player_id}", response_model=DraftBoardResponse)
def update_draft_state(
    player_id: int,
    payload: DraftUpdateRequest,
    source: str = Query("consensus"),
    draft_id: Optional[int] = Query(None),
):
    conn = get_connection()
    try:
        exists = conn.execute("SELECT 1 FROM baseball_players WHERE id = ?", (player_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="Player not found.")

        draft = _resolve_draft_or_404(conn, draft_id)
        cur_pick_row = conn.execute(
            "SELECT * FROM baseball_draft_picks WHERE draft_id = ? AND player_id = ?",
            (draft["id"], player_id),
        ).fetchone()
        cur_pk = dict(cur_pick_row) if cur_pick_row else {}
        was_available = cur_pk.get("status", "available") == "available"

        status = payload.status if payload.status is not None else cur_pk.get("status", "available")
        if status not in ("available", "my_team", "drafted"):
            raise HTTPException(status_code=400, detail="Invalid draft status.")

        num_teams = int(draft["num_teams"])
        draft_rounds = int(draft["draft_rounds"])
        total_picks = num_teams * draft_rounds
        cur_clock = int(draft["current_pick"])

        now_iso = datetime.now(timezone.utc).isoformat()

        # 1. Per-draft pick persistence (baseball_draft_picks)
        pick_fields_touched = any(
            f in payload.model_fields_set
            for f in ("status", "drafted_price", "drafted_round", "drafted_pick", "roster_slot")
        )
        if status == "available":
            if cur_pick_row is not None or pick_fields_touched:
                conn.execute(
                    "DELETE FROM baseball_draft_picks WHERE draft_id = ? AND player_id = ?",
                    (draft["id"], player_id),
                )
        else:
            price = payload.drafted_price if "drafted_price" in payload.model_fields_set else cur_pk.get("drafted_price")
            rnd = payload.drafted_round if "drafted_round" in payload.model_fields_set else cur_pk.get("drafted_round")
            pick = payload.drafted_pick if "drafted_pick" in payload.model_fields_set else cur_pk.get("drafted_pick")
            seq = cur_pk.get("draft_seq")
            slot = payload.roster_slot if payload.roster_slot is not None else cur_pk.get("roster_slot", "")
            if pick is None:
                pick = cur_clock
            if rnd is None:
                rnd = ((int(pick) - 1) // num_teams) + 1
            if seq is None:
                max_row = conn.execute(
                    "SELECT COALESCE(MAX(draft_seq), 0) AS m FROM baseball_draft_picks WHERE draft_id = ?",
                    (draft["id"],),
                ).fetchone()
                seq = int(max_row["m"]) + 1

            conn.execute(
                """
                INSERT INTO baseball_draft_picks (
                    draft_id, player_id, status, drafted_price, drafted_round,
                    drafted_pick, draft_seq, roster_slot, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(draft_id, player_id) DO UPDATE SET
                    status = excluded.status,
                    drafted_price = excluded.drafted_price,
                    drafted_round = excluded.drafted_round,
                    drafted_pick = excluded.drafted_pick,
                    draft_seq = excluded.draft_seq,
                    roster_slot = excluded.roster_slot,
                    updated_at = excluded.updated_at
                """,
                (draft["id"], player_id, status, price, rnd, pick, seq, slot, now_iso),
            )

        # 2. Global Scratch Pad scouting persistence (baseball_draft_state)
        cur_tag_row = conn.execute(
            "SELECT * FROM baseball_draft_state WHERE player_id = ?",
            (player_id,),
        ).fetchone()
        cur_tg = dict(cur_tag_row) if cur_tag_row else {}
        tag_fields_touched = any(f in payload.model_fields_set for f in ("tag", "notes", "queue_order"))
        if tag_fields_touched or cur_tag_row is not None:
            tag = payload.tag if payload.tag is not None else cur_tg.get("tag", "")
            notes = payload.notes if payload.notes is not None else cur_tg.get("notes", "")
            q_order = cur_tg.get("queue_order")
            if payload.queue_order is not None:
                q_order = payload.queue_order
            elif tag == "":
                q_order = None
            elif q_order is None:
                max_q = conn.execute(
                    "SELECT COALESCE(MAX(queue_order), 0) AS m FROM baseball_draft_state"
                ).fetchone()
                q_order = int(max_q["m"]) + 1

            conn.execute(
                """
                INSERT INTO baseball_draft_state (
                    player_id, status, queue_order, roster_slot, tag, notes, updated_at
                ) VALUES (?, 'available', ?, '', ?, ?, ?)
                ON CONFLICT(player_id) DO UPDATE SET
                    queue_order = excluded.queue_order,
                    tag = excluded.tag,
                    notes = excluded.notes,
                    updated_at = excluded.updated_at
                """,
                (player_id, q_order, tag, notes, now_iso),
            )

        conn.commit()

        if was_available and status in ("my_team", "drafted") and payload.auto_advance and cur_clock < total_picks:
            update_draft(conn, draft["id"], {"current_pick": cur_clock + 1})

        return DraftBoardResponse(**compute_draft_board(conn, source=source, draft_id=draft["id"]))
    finally:
        conn.close()


@router.get("/scratchpad", response_model=ScratchPadResponse)
def get_scratchpad(source: str = Query("consensus"), draft_id: Optional[int] = Query(None)):
    conn = get_connection()
    try:
        draft = _resolve_draft_or_404(conn, draft_id)
        return ScratchPadResponse(**compute_scratchpad(conn, source=source, draft_id=draft["id"]))
    finally:
        conn.close()


@router.put("/scratchpad/reorder", response_model=ScratchPadResponse)
def reorder_scratchpad(
    payload: ScratchPadReorderRequest,
    source: str = Query("consensus"),
    draft_id: Optional[int] = Query(None),
):
    conn = get_connection()
    try:
        draft = _resolve_draft_or_404(conn, draft_id)
        now_iso = datetime.now(timezone.utc).isoformat()
        for idx, pid in enumerate(payload.player_ids, start=1):
            conn.execute(
                "UPDATE baseball_draft_state SET queue_order = ?, updated_at = ? WHERE player_id = ?",
                (idx, now_iso, pid),
            )
        conn.commit()
        return ScratchPadResponse(**compute_scratchpad(conn, source=source, draft_id=draft["id"]))
    finally:
        conn.close()


# ---------------- Fantasy News Wire & YouTube Hub ----------------

@router.get("/news", response_model=BaseballNewsResponse)
def get_baseball_news_feed(
    draft_id: Optional[int] = Query(None),
    category: str = Query("All"),
    publisher: str = Query("All"),
    topic: str = Query("all"),
    only_tagged: bool = Query(False),
    only_my_team: bool = Query(False),
    q: str = Query(""),
    refresh: bool = Query(False),
):
    conn = get_connection()
    try:
        draft = _resolve_draft_or_404(conn, draft_id)
        data = get_baseball_news(conn, draft_id=draft["id"], force_refresh=refresh)
        articles = data["articles"]

        cat_c = category.strip().lower()
        if cat_c and cat_c != "all":
            articles = [a for a in articles if str(a.get("category") or "").lower() == cat_c]

        pub_c = publisher.strip().lower()
        if pub_c and pub_c != "all":
            articles = [a for a in articles if str(a.get("publisher") or "").lower() == pub_c]

        topic_c = topic.strip().lower()
        if topic_c and topic_c != "all":
            articles = [a for a in articles if topic_c in [t.lower() for t in (a.get("topics") or [])]]

        if only_tagged:
            articles = [a for a in articles if a.get("mentions_tagged")]

        if only_my_team:
            articles = [a for a in articles if a.get("mentions_my_team")]

        q_c = q.strip().lower()
        if q_c:
            articles = [
                a
                for a in articles
                if q_c in str(a.get("title") or "").lower()
                or q_c in str(a.get("summary") or "").lower()
                or any(q_c in m["name"].lower() for m in (a.get("matched_players") or []))
            ]

        return BaseballNewsResponse(
            articles=articles,
            feeds=data["feeds"],
            categories=data["categories"],
            publishers=data["publishers"],
            updated_at=data["updated_at"],
            has_gemini_key=data["has_gemini_key"],
        )
    finally:
        conn.close()


@router.get("/news/feeds", response_model=List[BaseballNewsFeedItem])
def get_baseball_news_feeds():
    conn = get_connection()
    try:
        return [BaseballNewsFeedItem(**f) for f in list_news_feeds(conn)]
    finally:
        conn.close()


@router.post("/news/feeds", response_model=BaseballNewsFeedItem)
def create_baseball_news_feed(payload: BaseballNewsFeedCreateRequest):
    conn = get_connection()
    try:
        created = add_news_feed(
            conn,
            publisher=payload.publisher,
            url=payload.url,
            category=payload.category,
        )
        return BaseballNewsFeedItem(**created)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/news/feeds/{feed_id}")
def remove_baseball_news_feed(feed_id: int):
    conn = get_connection()
    try:
        delete_news_feed(conn, feed_id)
        return {"deleted_feed_id": feed_id}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/news/digest", response_model=BaseballNewsDigestResponse)
def build_baseball_news_digest(
    draft_id: Optional[int] = Query(None),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        return BaseballNewsDigestResponse(
            **generate_baseball_news_digest(conn, draft_id=draft_id, force_refresh=force)
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/news/local-badges", response_model=Optional[LocalPlayerBadgesResponse])
def read_local_player_badges():
    conn = get_connection()
    try:
        cached = get_cached_local_player_badges(conn)
        return LocalPlayerBadgesResponse(**cached) if cached else None
    finally:
        conn.close()


@router.post("/news/local-badges", response_model=LocalPlayerBadgesResponse)
def build_local_player_badges(force: bool = Query(True)):
    conn = get_connection()
    try:
        return LocalPlayerBadgesResponse(
            **run_local_player_badge_tagger(conn, force_refresh=force)
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/players/{player_id}/news", response_model=List[BaseballNewsArticle])
def get_single_player_news(player_id: int, limit: int = Query(8, ge=1, le=25)):
    conn = get_connection()
    try:
        return [BaseballNewsArticle(**a) for a in get_player_news(conn, player_id, limit=limit)]
    finally:
        conn.close()


@router.get("/youtube", response_model=BaseballYouTubeFeedResponse)
def get_baseball_youtube(
    draft_id: Optional[int] = Query(None),
    channel_id: str = Query("all"),
    only_tagged: bool = Query(False),
    only_my_team: bool = Query(False),
    q: str = Query(""),
    refresh: bool = Query(False),
):
    conn = get_connection()
    try:
        draft = _resolve_draft_or_404(conn, draft_id)
        data = get_baseball_youtube_feed(conn, draft_id=draft["id"], force_refresh=refresh)
        videos = data["videos"]

        ch_c = channel_id.strip()
        if ch_c and ch_c.lower() != "all":
            videos = [v for v in videos if v["channel_id"] == ch_c]

        if only_tagged:
            videos = [v for v in videos if v.get("mentions_tagged")]

        if only_my_team:
            videos = [v for v in videos if v.get("mentions_my_team")]

        q_c = q.strip().lower()
        if q_c:
            videos = [
                v
                for v in videos
                if q_c in str(v.get("title") or "").lower()
                or q_c in str(v.get("description") or "").lower()
                or q_c in str(v.get("channel_name") or "").lower()
                or any(q_c in m["name"].lower() for m in (v.get("matched_players") or []))
            ]

        return BaseballYouTubeFeedResponse(
            channels=data["channels"],
            videos=videos,
            updated_at=data["updated_at"],
            has_gemini_key=data["has_gemini_key"],
        )
    finally:
        conn.close()


@router.post("/youtube/channels", response_model=BaseballYouTubeChannel)
def create_baseball_youtube_channel(payload: BaseballYouTubeChannelCreateRequest):
    conn = get_connection()
    try:
        ch = add_baseball_youtube_channel(conn, payload.channel_input, category=payload.category)
        return BaseballYouTubeChannel(**ch)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/youtube/channels/{channel_id}")
def remove_baseball_youtube_channel(channel_id: str):
    conn = get_connection()
    try:
        delete_baseball_youtube_channel(conn, channel_id)
        return {"deleted_channel_id": channel_id}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/youtube/analyze", response_model=BaseballYouTubeAnalysis)
def analyze_baseball_video(payload: BaseballYouTubeAnalyzeRequest):
    conn = get_connection()
    try:
        res = analyze_baseball_youtube_video(
            conn,
            url_or_id=payload.url_or_id,
            force_refresh=payload.force_refresh,
        )
        return BaseballYouTubeAnalysis(**res)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()
