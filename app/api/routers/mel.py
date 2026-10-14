from datetime import datetime

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import SessionDep
from app.db import crud
from app.db.schemas import MelResponse
from app.utils import BMU_IDS

router = APIRouter(prefix="/mel", tags=["MEL"])


@router.get("/total", response_model=list[MelResponse])
def get_mel_total(
    session: SessionDep,
    time_from: datetime = Query(...),
    time_to: datetime = Query(...),
):
    """Somme des MEL des 4 unités Sofia (bmu_id SOFIA_TOTAL), une ligne par settlement period.

    Seules les périodes où les 4 unités ont un MEL sont renvoyées.
    """
    records = crud.get_mel_totals(session, time_from, time_to)
    return [MelResponse.model_validate(r) for r in records]


@router.get("/{bmu_id}", response_model=list[MelResponse])
def get_mel(
    bmu_id: str,
    session: SessionDep,
    time_from: datetime = Query(...),
    time_to: datetime = Query(...),
):
    if bmu_id not in BMU_IDS:
        raise HTTPException(400, f"Unknown bmu_id: {bmu_id}")
    records = crud.get_mel_records(session, bmu_id, time_from, time_to)
    return [MelResponse.model_validate(r) for r in records]
