from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import SessionDep
from app.db import crud
from app.db.schemas import (
    B1610Response,
    B1610LatestSettlementPeriod,
    B1610TopProductionWindows,
)
from app.utils import BMU_IDS

router = APIRouter(prefix="/b1610", tags=["B1610"])
SOFIA_BMUS = [b for b in BMU_IDS if b.startswith("T_SOFOW-")]

@router.get("/latest-settlement-period", response_model=B1610LatestSettlementPeriod)
def b1610_latest_settlement(
    session: SessionDep,
    bmu_id: Optional[str] = Query(default=None),
):
    if bmu_id and bmu_id not in BMU_IDS:
        raise HTTPException(400, f"Unknown bmu_id: {bmu_id}")
    return crud.get_latest_settlement_period_b1610(session, bmu_id)

@router.get("/top-production", response_model=B1610TopProductionWindows)
def top_production_windows(session: SessionDep):
    return crud.get_top_production_windows_b1610(session, SOFIA_BMUS)


@router.get("/{bmu_id}", response_model=list[B1610Response])
def get_b1610(
    bmu_id: str,
    session: SessionDep,
    time_from: datetime = Query(...),
    time_to: datetime = Query(...),
):
    if bmu_id not in BMU_IDS:
        raise HTTPException(400, f"Unknown bmu_id: {bmu_id}")
    records = crud.get_b1610_records(session, bmu_id, time_from, time_to)
    return [B1610Response.model_validate(r) for r in records]
