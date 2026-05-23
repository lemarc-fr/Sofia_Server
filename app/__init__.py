import logging
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from sqlmodel import Session

from app.db.database import get_session, init_db
from app.db import crud
from app.db.schemas import (
    PnCreate,
    PnResponse,
    PnDateRange,
    PnLatestSettlementPeriod,
    RemitCreate,
    RemitResponse,
)
from app.utils import BMU_IDS
from app.scheduler import create_scheduler, run_backfill, refresh_remit

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db()
        logger.info("[startup] Database initialised")

        await run_backfill()

        scheduler = create_scheduler()
        scheduler.start()
        logger.info("[startup] Scheduler started — jobs: %s", scheduler.get_jobs())

        yield

        scheduler.shutdown(wait=False)
        logger.info("[shutdown] Scheduler stopped")

    app = FastAPI(title="Sofia Wind Farm API", lifespan=lifespan)

    SessionDep = Annotated[Session, Depends(get_session)]

    # -----------------------------------------------------------------------
    # PN endpoints
    # -----------------------------------------------------------------------

    @app.post("/pn", response_model=PnResponse, tags=["PN"])
    def create_or_update_pn(data: PnCreate, session: SessionDep):
        return crud.upsert_pn(session, data)

    @app.get("/pn/date-range", response_model=PnDateRange, tags=["PN"])
    def pn_date_range(session: SessionDep):
        return crud.get_pn_date_range(session)

    @app.get("/pn/latest-settlement-period", response_model=PnLatestSettlementPeriod, tags=["PN"])
    def pn_latest_settlement(
        session: SessionDep,
        bmu_id: Optional[str] = Query(default=None),
    ):
        if bmu_id and bmu_id not in BMU_IDS:
            raise HTTPException(400, f"Unknown bmu_id: {bmu_id}")
        return crud.get_latest_settlement_period(session, bmu_id)

    @app.get("/pn/{bmu_id}", response_model=list[PnResponse], tags=["PN"])
    def get_pn(
        bmu_id: str,
        session: SessionDep,
        time_from: datetime = Query(...),
        time_to: datetime = Query(...),
    ):
        if bmu_id not in BMU_IDS:
            raise HTTPException(400, f"Unknown bmu_id: {bmu_id}")
        return crud.get_pn_records(session, bmu_id, time_from, time_to)

    # -----------------------------------------------------------------------
    # REMIT endpoints
    # -----------------------------------------------------------------------

    @app.post("/remit", response_model=RemitResponse, tags=["REMIT"])
    def create_remit(data: RemitCreate, session: SessionDep):
        return crud.insert_remit(session, data)

    @app.get("/remit", response_model=list[RemitResponse], tags=["REMIT"])
    def list_remits(
        session: SessionDep,
        bmu_id: Optional[str] = Query(default=None),
        event_status: Optional[str] = Query(default=None),
        limit: int = Query(default=100, le=500),
        offset: int = Query(default=0, ge=0),
    ):
        return crud.list_remits(session, bmu_id, event_status, limit, offset)

    @app.get("/remit/active/{bmu_id}", response_model=list[RemitResponse], tags=["REMIT"])
    def active_remits(bmu_id: str, session: SessionDep):
        if bmu_id not in BMU_IDS:
            raise HTTPException(400, f"Unknown bmu_id: {bmu_id}")
        return crud.get_active_remits(session, bmu_id)

    @app.get("/remit/{remit_id}", response_model=RemitResponse, tags=["REMIT"])
    def get_remit(remit_id: int, session: SessionDep):
        record = crud.get_remit_by_id(session, remit_id)
        if not record:
            raise HTTPException(404, "REMIT not found")
        return record

    @app.post("/remit/refresh", tags=["REMIT"])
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

    return app