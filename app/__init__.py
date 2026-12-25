import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware

from app import analytics
from app.api.routers.pn import router as pn_router
from app.api.routers.remit import router as remit_router
from app.api.routers.visual import router as visual_router
from app.api.routers.weather import router as weather_router
from app.api.routers.b1610 import router as b1610_router
from app.api.routers.quality import router as quality_router
from app.api.routers.mel import router as mel_router
from app.api.routers.uou import router as uou_router
from app.api.routers.agws import router as agws_router
from app.db.database import init_db
from app.scheduler import create_scheduler, run_backfill
from app.utils import SERVERLESS
from app.web import router as web_router, static_files

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if SERVERLESS:
            # Une instance démarre à chaque pic de trafic : ni migration, ni backfill, ni scheduler.
            yield
            return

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
    # Les séries JSON (~1 Mo par BMU) se compressent 12 à 24 fois ; OkHttp et URLSession
    # décompressent de façon transparente.
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    # Statistiques d'usage de l'API dans Umami (app/analytics.py)
    analytics.install(app)
    if SERVERLESS:
        from app import serverless
        serverless.install(app)

    app.include_router(pn_router)
    app.include_router(remit_router)
    app.include_router(weather_router)
    app.include_router(visual_router)
    app.include_router(b1610_router)
    app.include_router(quality_router)
    app.include_router(mel_router)
    app.include_router(uou_router)
    app.include_router(agws_router)

    # Version web de l'app (https://sofia.lemarc.fr/)
    app.include_router(web_router)
    app.mount("/static", static_files, name="static")

    return app