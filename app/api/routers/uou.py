from datetime import date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import SessionDep
from app.db import crud
from app.db.schemas import UouResponse
from app.utils import BMU_IDS

router = APIRouter(prefix="/uou2t14d", tags=["UOU2T14D"])


def _from(date_from: Optional[date]) -> date:
    return date_from or datetime.now(timezone.utc).date()


@router.get("/total", response_model=list[UouResponse])
def get_uou_total(session: SessionDep, date_from: Optional[date] = Query(default=None)):
    """Puissance utilisable prévue des 4 unités Sofia par jour, à partir de date_from (défaut : aujourd'hui UTC).

    Seuls les jours où les 4 unités ont une prévision sont renvoyés.
    """
    return crud.get_uou_totals(session, _from(date_from))


@router.get("/{bmu_id}", response_model=list[UouResponse])
def get_uou(bmu_id: str, session: SessionDep, date_from: Optional[date] = Query(default=None)):
    if bmu_id not in BMU_IDS:
        raise HTTPException(400, f"Unknown bmu_id: {bmu_id}")
    return [UouResponse.model_validate(r) for r in crud.get_uou_records(session, bmu_id, _from(date_from))]
