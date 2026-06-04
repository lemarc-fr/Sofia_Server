import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routers.pn import router as pn_router
from app.api.routers.remit import router as remit_router
from app.api.routers.visual import router as visual_router
from app.api.routers.weather import router as weather_router
from app.api.routers.b1610 import router as b1610_router
from app.db.database import init_db
from app.scheduler import create_scheduler, run_backfill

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

    app.include_router(pn_router)
    app.include_router(remit_router)
    app.include_router(weather_router)
    app.include_router(visual_router)
    app.include_router(b1610_router)

    return app