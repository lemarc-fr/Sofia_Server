from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Query

from app.api.deps import SessionDep
from app.db import crud
from app.db.schemas import AgwsLatest, AgwsResponse

router = APIRouter(prefix="/agws", tags=["AGWS"])


@router.get("/latest", response_model=AgwsLatest)
def agws_latest(session: SessionDep):
    """Dernière demi-heure publiée : éolien en mer, éolien terrestre et solaire de Grande-Bretagne (MW)."""
    return crud.get_agws_latest(session)


@router.get("", response_model=list[AgwsResponse])
def get_agws(
    session: SessionDep,
    time_from: datetime = Query(...),
    time_to: datetime = Query(...),
    psr_type: Optional[str] = Query(default=None, description="Wind Offshore, Wind Onshore or Solar"),
):
    records = crud.get_agws_records(session, time_from, time_to, psr_type)
    return [AgwsResponse.model_validate(r) for r in records]
