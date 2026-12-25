from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import REFRESH_GUARD, SessionDep
from app.db import crud
from app.db.schemas import (
    PnResponse,
    PnDateRange,
    PnLatestSettlementPeriod,
    PnTopProductionWindows,
)
from app.scheduler import fetch_next_pn
from app.utils import BMU_IDS, SOFIA_BMUS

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

@router.post("/refresh", dependencies=REFRESH_GUARD)
async def force_refresh_pn():

    records = await fetch_next_pn()
    return {
        "records_fetched": len(records) if records else None,
    }


@router.get("/top-production", response_model=PnTopProductionWindows)
def top_production_windows(session: SessionDep):
    return crud.get_top_production_windows(session, SOFIA_BMUS)


@router.get("/total", response_model=list[PnResponse])
def get_pn_total(
    session: SessionDep,
    time_from: datetime = Query(...),
    time_to: datetime = Query(...),
):
    """Somme des 4 unités Sofia (bmu_id SOFIA_TOTAL), une ligne par settlement period.

    Seules les périodes où les 4 unités ont un PN sont renvoyées.
    """
    records = crud.get_pn_totals(session, time_from, time_to)
    return [PnResponse.model_validate(r) for r in records]


@router.get("/{bmu_id}", response_model=list[PnResponse])
def get_pn(
    bmu_id: str,
    session: SessionDep,
    time_from: datetime = Query(...),
    time_to: datetime = Query(...),
):
    if bmu_id not in BMU_IDS:
        raise HTTPException(400, f"Unknown bmu_id: {bmu_id}")
    records = crud.get_pn_records(session, bmu_id, time_from, time_to)
    return [PnResponse.model_validate(r) for r in records]
