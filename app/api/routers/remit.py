import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import SessionDep
from app.db import crud
from app.db.schemas import RemitCreate, RemitResponse
from app.scheduler import refresh_remit
from app.utils import BMU_IDS

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/remit", tags=["REMIT"])


@router.post("", response_model=RemitResponse)
def create_remit(data: RemitCreate, session: SessionDep):
    return crud.insert_remit(session, data)


@router.get("", response_model=list[RemitResponse])
def list_remits(
    session: SessionDep,
    bmu_id: Optional[str] = Query(default=None),
    event_status: Optional[str] = Query(default=None),
    limit: int = Query(default=100, le=500),
    offset: int = Query(default=0, ge=0),
):
    return crud.list_remits(session, bmu_id, event_status, limit, offset)


@router.get("/active/{bmu_id}", response_model=list[RemitResponse])
def active_remits(bmu_id: str, session: SessionDep):
    if bmu_id not in BMU_IDS:
        raise HTTPException(400, f"Unknown bmu_id: {bmu_id}")
    return crud.get_active_remits(session, bmu_id)


@router.get("/{remit_id}", response_model=RemitResponse)
def get_remit(remit_id: int, session: SessionDep):
    record = crud.get_remit_by_id(session, remit_id)
    if not record:
        raise HTTPException(404, "REMIT not found")
    return record


@router.post("/refresh")
async def force_refresh_remit():
    """Force un re-fetch immédiat de tous les REMIT actifs depuis l'API Elexon.

    Utile après un incident ou pour forcer une mise à jour sans attendre HH:00.
    Retourne le nombre d'enregistrements sauvegardés.
    """
    try:
        saved = await refresh_remit()
    except Exception as exc:
        logger.error("[route] force_refresh_remit failed: %s", exc, exc_info=True)
        raise HTTPException(502, f"Fetch failed: {exc}") from exc
    return {"saved": saved}

