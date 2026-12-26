from datetime import date
import os
import sqlite3
import tempfile
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query, Response

from ..db import get_alpha_connection as get_connection
from ..models import (
    AiBriefRequest,
    ClosedTradesScorecardResponse,
    PortfolioAiReviewResponse,
    PortfolioAutoPlanLevelsRequest,
    PortfolioCashFlowRequest,
    PortfolioCashUpdate,
    PortfolioCorrelationResponse,
    PortfolioCsvImportRequest,
    PortfolioCsvImportResponse,
    PortfolioHistoryResponse,
    PortfolioHoldingCreate,
    PortfolioHoldingUpdate,
    HoldingSleeveUpdate,
    PortfolioSummaryResponse,
    PortfolioSwapExecuteRequest,
    PortfolioSwapExecuteResponse,
    PortfolioSwapSimulateRequest,
    PortfolioSwapSimulateResponse,
    PortfolioTradeRequest,
    PortfolioTransactionItem,
    PortfolioTransactionMetaUpdate,
)
from ..portfolio import (
    apply_cash_flow,
    auto_plan_portfolio_levels,
    delete_holding,
    delete_transaction,
    execute_portfolio_swap,
    execute_trade,
    export_portfolio_csv,
    generate_portfolio_review,
    get_cached_portfolio_review,
    get_closed_trades_scorecard,
    get_portfolio_correlation,
    get_portfolio_history,
    get_portfolio_summary,
    get_portfolio_xray,
    import_portfolio_csv,
    list_transactions,
    simulate_portfolio_swap,
    update_holding,
    update_holding_sleeve,
    update_portfolio_cash,
    update_transaction_meta,
    upsert_holding,
)

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])


@router.get("", response_model=PortfolioSummaryResponse)
def read_portfolio(
    include_extended: bool = Query(default=False),
    force_extended: bool = Query(default=False),
):
    conn = get_connection()
    try:
        return get_portfolio_summary(
            conn,
            include_extended=include_extended,
            force_extended=force_extended,
        )
    finally:
        conn.close()


@router.get("/export.csv")
def export_portfolio_holdings_csv():
    conn = get_connection()
    try:
        csv_body = export_portfolio_csv(conn)
        return Response(
            content=csv_body,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="alpha-portfolio.csv"'},
        )
    finally:
        conn.close()


@router.post("/import-csv", response_model=PortfolioCsvImportResponse)
def import_portfolio_holdings_csv(payload: PortfolioCsvImportRequest):
    conn = get_connection()
    try:
        return import_portfolio_csv(
            conn,
            payload.csv_text,
            mode=payload.mode,
            adjust_cash=payload.adjust_cash,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/backup.db")
def download_alpha_sqlite_backup():
    tmp_path: Optional[str] = None
    src_conn = get_connection()
    dst_conn: Optional[sqlite3.Connection] = None
    try:
        fd, tmp_path = tempfile.mkstemp(prefix="alpha-backup-", suffix=".db")
        os.close(fd)
        dst_conn = sqlite3.connect(tmp_path)
        src_conn.backup(dst_conn)
        dst_conn.close()
        dst_conn = None
        with open(tmp_path, "rb") as fh:
            db_bytes = fh.read()
        stamp = date.today().isoformat()
        return Response(
            content=db_bytes,
            media_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="alpha-backup-{stamp}.db"'},
        )
    finally:
        if dst_conn is not None:
            dst_conn.close()
        src_conn.close()
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


@router.post("/holdings", response_model=PortfolioSummaryResponse)
def add_portfolio_holding(payload: PortfolioHoldingCreate):
    conn = get_connection()
    try:
        return upsert_holding(
            conn,
            symbol=payload.symbol,
            shares=payload.shares,
            avg_cost=payload.avg_cost,
            stop_loss=payload.stop_loss,
            price_target=payload.price_target,
            target_weight_pct=payload.target_weight_pct,
            sleeve=payload.sleeve,
            adjust_cash=payload.adjust_cash,
            notes=payload.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.put("/holdings/{symbol}", response_model=PortfolioSummaryResponse)
def edit_portfolio_holding(symbol: str, payload: PortfolioHoldingUpdate):
    conn = get_connection()
    try:
        return update_holding(
            conn,
            symbol=symbol,
            shares=payload.shares,
            avg_cost=payload.avg_cost,
            stop_loss=payload.stop_loss,
            price_target=payload.price_target,
            target_weight_pct=payload.target_weight_pct,
            sleeve=payload.sleeve,
            adjust_cash=payload.adjust_cash,
            execution_price=payload.execution_price,
            notes=payload.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.patch("/holdings/{symbol}/sleeve", response_model=PortfolioSummaryResponse)
def patch_holding_sleeve(symbol: str, payload: HoldingSleeveUpdate):
    conn = get_connection()
    try:
        return update_holding_sleeve(conn, symbol=symbol, sleeve=payload.sleeve)
    except ValueError as exc:
        raise HTTPException(status_code=404 if "not found" in str(exc).lower() else 400, detail=str(exc))
    finally:
        conn.close()


@router.post("/holdings/{symbol}/trade", response_model=PortfolioSummaryResponse)
def trade_portfolio_holding(symbol: str, payload: PortfolioTradeRequest):
    conn = get_connection()
    try:
        return execute_trade(
            conn,
            symbol=symbol,
            action=payload.action,
            shares=payload.shares,
            price=payload.price,
            adjust_cash=payload.adjust_cash,
            stop_loss=payload.stop_loss,
            price_target=payload.price_target,
            target_weight_pct=payload.target_weight_pct,
            notes=payload.notes,
            exit_tag=payload.exit_tag,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/holdings/{symbol}", response_model=PortfolioSummaryResponse)
def remove_portfolio_holding(
    symbol: str,
    adjust_cash: bool = Query(default=False),
    sale_price: Optional[float] = Query(default=None),
):
    conn = get_connection()
    try:
        return delete_holding(conn, symbol, adjust_cash=adjust_cash, sale_price=sale_price)
    except ValueError as exc:
        raise HTTPException(status_code=404 if "not found" in str(exc).lower() else 400, detail=str(exc))
    finally:
        conn.close()


@router.post("/holdings/auto-plan", response_model=PortfolioSummaryResponse)
def auto_plan_holdings_levels(
    payload: PortfolioAutoPlanLevelsRequest = PortfolioAutoPlanLevelsRequest(),
):
    conn = get_connection()
    try:
        return auto_plan_portfolio_levels(
            conn,
            symbol=payload.symbol,
            atr_multiplier=payload.atr_multiplier,
            overwrite=payload.overwrite,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/swap/simulate", response_model=PortfolioSwapSimulateResponse)
def preview_portfolio_swap(payload: PortfolioSwapSimulateRequest):
    conn = get_connection()
    try:
        return simulate_portfolio_swap(conn, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/swap/execute", response_model=PortfolioSwapExecuteResponse)
def run_portfolio_swap(payload: PortfolioSwapExecuteRequest):
    conn = get_connection()
    try:
        return execute_portfolio_swap(conn, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.put("/cash", response_model=PortfolioSummaryResponse)
def set_portfolio_cash(payload: PortfolioCashUpdate):
    conn = get_connection()
    try:
        return update_portfolio_cash(conn, payload.cash, cash_apy_pct=payload.cash_apy_pct)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/cash-flow", response_model=PortfolioSummaryResponse)
def post_portfolio_cash_flow(payload: PortfolioCashFlowRequest):
    conn = get_connection()
    try:
        return apply_cash_flow(conn, payload.action, payload.amount, notes=payload.notes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/transactions", response_model=List[PortfolioTransactionItem])
def read_portfolio_transactions(limit: int = Query(default=50, ge=1, le=200)):
    conn = get_connection()
    try:
        return list_transactions(conn, limit=limit)
    finally:
        conn.close()


@router.get("/closed-trades", response_model=ClosedTradesScorecardResponse)
def read_closed_trades(timeframe: str = Query(default="all")):
    conn = get_connection()
    try:
        return get_closed_trades_scorecard(conn, timeframe=timeframe)
    finally:
        conn.close()


@router.patch("/transactions/{tx_id}", response_model=PortfolioTransactionItem)
def patch_portfolio_transaction_meta(tx_id: int, payload: PortfolioTransactionMetaUpdate):
    conn = get_connection()
    try:
        return update_transaction_meta(
            conn,
            tx_id=tx_id,
            exit_tag=payload.exit_tag,
            notes=payload.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.delete("/transactions/{tx_id}", response_model=PortfolioSummaryResponse)
def remove_portfolio_transaction(tx_id: int):
    conn = get_connection()
    try:
        return delete_transaction(conn, tx_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.get("/history", response_model=PortfolioHistoryResponse)
def read_portfolio_history(
    period: str = Query(default="3M"),
    mode: str = Query(default="auto"),
):
    conn = get_connection()
    try:
        return get_portfolio_history(conn, period=period, mode=mode)
    finally:
        conn.close()


@router.get("/xray")
def read_portfolio_xray():
    conn = get_connection()
    try:
        return get_portfolio_xray(conn)
    finally:
        conn.close()


@router.get("/correlation", response_model=PortfolioCorrelationResponse)
def read_portfolio_correlation(lookback_days: int = Query(default=90, ge=20, le=252)):
    conn = get_connection()
    try:
        return get_portfolio_correlation(conn, lookback_days=lookback_days)
    finally:
        conn.close()


@router.get("/ai-review", response_model=Optional[PortfolioAiReviewResponse])
def read_cached_review():
    conn = get_connection()
    try:
        return get_cached_portfolio_review(conn)
    finally:
        conn.close()


@router.post("/ai-review", response_model=PortfolioAiReviewResponse)
def create_portfolio_review(payload: AiBriefRequest = AiBriefRequest()):
    conn = get_connection()
    try:
        return generate_portfolio_review(
            conn,
            force_refresh=payload.force_refresh,
            local_only=payload.local_only,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


from pydantic import BaseModel, Field
from typing import Dict


class RebalanceTargetsRequest(BaseModel):
    target_weights: Dict[str, float] = Field(default_factory=dict)
    stage_buys_to_prebuy: bool = False


class ThesisUpsertRequest(BaseModel):
    thesis_summary: str = ""
    assumptions: List[str] = Field(default_factory=list)
    invalidation_rule: str = ""
    entry_price: Optional[float] = None
    status: str = "active"


class ThesisCheckpointRequest(BaseModel):
    horizon: str = "Ad-hoc"
    verdict: str = "Intact"
    notes: str = ""


@router.get("/risk-xray")
def read_portfolio_risk_xray(period: str = Query(default="1Y")):
    from ..quant_lab import compute_portfolio_risk_xray

    conn = get_connection()
    try:
        return compute_portfolio_risk_xray(conn, period=period)
    finally:
        conn.close()


@router.get("/brinson")
def read_portfolio_brinson(period: str = Query(default="1Y")):
    from ..quant_lab import compute_brinson_attribution

    conn = get_connection()
    try:
        return compute_brinson_attribution(conn, period=period)
    finally:
        conn.close()


@router.post("/rebalance/preview")
def preview_rebalance_endpoint(payload: RebalanceTargetsRequest):
    from ..quant_lab import preview_portfolio_rebalance

    conn = get_connection()
    try:
        return preview_portfolio_rebalance(conn, payload.target_weights)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/rebalance/apply")
def apply_rebalance_endpoint(payload: RebalanceTargetsRequest):
    from ..quant_lab import apply_rebalance_targets

    conn = get_connection()
    try:
        return apply_rebalance_targets(
            conn,
            payload.target_weights,
            stage_buys_to_prebuy=payload.stage_buys_to_prebuy,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/shadow-account")
def read_shadow_account(timeframe: str = Query(default="all")):
    from ..quant_lab import compute_shadow_account

    conn = get_connection()
    try:
        return compute_shadow_account(conn, timeframe=timeframe)
    finally:
        conn.close()


@router.get("/theses")
def read_holding_thesis_statuses():
    from ..theses import list_holding_thesis_statuses

    conn = get_connection()
    try:
        return list_holding_thesis_statuses(conn)
    finally:
        conn.close()


@router.get("/theses/{symbol}")
def read_symbol_thesis(symbol: str):
    from ..theses import get_thesis_for_symbol

    conn = get_connection()
    try:
        return get_thesis_for_symbol(conn, symbol)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.put("/theses/{symbol}")
def save_symbol_thesis(symbol: str, payload: ThesisUpsertRequest):
    from ..theses import upsert_thesis

    conn = get_connection()
    try:
        return upsert_thesis(
            conn,
            symbol,
            thesis_summary=payload.thesis_summary,
            assumptions=payload.assumptions,
            invalidation_rule=payload.invalidation_rule,
            entry_price=payload.entry_price,
            status=payload.status,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/theses/{symbol}/seed-memo")
def seed_symbol_thesis_from_memo(symbol: str):
    from ..theses import seed_thesis_from_cached_memo

    conn = get_connection()
    try:
        return seed_thesis_from_cached_memo(conn, symbol)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/theses/{symbol}/checkpoints")
def create_symbol_thesis_checkpoint(symbol: str, payload: ThesisCheckpointRequest):
    from ..theses import add_thesis_checkpoint

    conn = get_connection()
    try:
        return add_thesis_checkpoint(
            conn,
            symbol,
            horizon=payload.horizon,
            verdict=payload.verdict,
            notes=payload.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()
