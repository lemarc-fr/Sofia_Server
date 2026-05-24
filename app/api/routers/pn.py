from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import SessionDep
from app.db import crud
from app.db.schemas import PnCreate, PnResponse, PnDateRange, PnLatestSettlementPeriod
from app.scheduler import fetch_next_pn
from app.utils import BMU_IDS

router = APIRouter(prefix="/pn", tags=["PN"])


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

@router.post("/refresh")
async def force_refresh_pn():
    from app.db.schemas import PnLatestSettlementPeriod
    from app.db import crud
    from sqlmodel import Session
    from app.db.database import engine

    with Session(engine) as session:
        lsp: PnLatestSettlementPeriod = crud.get_latest_settlement_period(session)

    records = await fetch_next_pn()
    return {
        "lsp": lsp.model_dump(),
        "records_fetched": len(records) if records else None,
    }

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

