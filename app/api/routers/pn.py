from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import SessionDep
from app.db import crud
from app.db.schemas import PnCreate, PnResponse, PnDateRange, PnLatestSettlementPeriod
from app.utils import BMU_IDS

router = APIRouter(prefix="/pn", tags=["PN"])


@router.post("", response_model=PnResponse)
def create_or_update_pn(data: PnCreate, session: SessionDep):
    return crud.upsert_pn(session, data)


@router.get("/date-range", response_model=PnDateRange)
def pn_date_range(session: SessionDep):
    return crud.get_pn_date_range(session)


@router.get("/latest-settlement-period", response_model=PnLatestSettlementPeriod)
def pn_latest_settlement(
    session: SessionDep,
    bmu_id: Optional[str] = Query(default=None),
):
    if bmu_id and bmu_id not in BMU_IDS:
        raise HTTPException(400, f"Unknown bmu_id: {bmu_id}")
    return crud.get_latest_settlement_period(session, bmu_id)


@router.get("/{bmu_id}", response_model=list[PnResponse])
def get_pn(
    bmu_id: str,
    session: SessionDep,
    time_from: datetime = Query(...),
    time_to: datetime = Query(...),
):
    if bmu_id not in BMU_IDS:
        raise HTTPException(400, f"Unknown bmu_id: {bmu_id}")
    return crud.get_pn_records(session, bmu_id, time_from, time_to)

