# TODO : gérer dynamiquement le 48 

"""Tâches périodiques et backfill au démarrage."""

import logging
from datetime import datetime, timezone, timedelta

import httpx
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlmodel import Session

from app.db.database import engine
from app.db import crud
from app.db.schemas import PnCreate, RemitCreate, PnLatestSettlementPeriod, WeatherCreate
from app.fetch import fetch_pn_backfill, fetch_active_remit, fetch_weather_backfill
from app.fetch.pn import fetch_day_pn
from app.utils import BACKFILL_START_DEFAULT

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers : persistance en base
# ---------------------------------------------------------------------------

def _save_pn_list(records: list[dict]) -> int:
    saved = 0
    with Session(engine) as session:
        for item in records:
            try:
                crud.upsert_pn(session, PnCreate(**item))
                saved += 1
            except Exception as exc:
                logger.warning("PN save error for %s: %s", item.get("bmu_id"), exc)
    return saved


def _save_remit_list(records: list[dict]) -> int:
    saved = 0
    with Session(engine) as session:
        for item in records:
            try:
                crud.insert_remit(session, RemitCreate(**item))
                saved += 1
            except Exception as exc:
                session.rollback()
                logger.warning("REMIT save error for %s: %s", item.get("id"), exc)
    return saved


def _save_weather_list(records: list[dict]) -> int:
    saved = 0
    with Session(engine) as session:
        for item in records:
            try:
                crud.upsert_weather(session, WeatherCreate(**item))
                saved += 1
            except Exception as exc:
                logger.warning("WEATHER save error for %s: %s", item.get("time_from"), exc)
    return saved


# ---------------------------------------------------------------------------
# refresh_remit : partagé entre scheduler et route POST /remit/refresh
# ---------------------------------------------------------------------------

async def refresh_remit() -> int:
    """Fetche et upsert tous les REMIT actifs.

    Retourne le nombre d'enregistrements sauvegardés.
    Appelable depuis le scheduler ET depuis la route force-refresh.
    """
    records = await fetch_active_remit()
    logger.info("[remit] %d records reçus de l'API", len(records))
    saved = _save_remit_list(records)
    logger.info("[remit] refresh : %d records saved", saved)
    return saved


async def refresh_weather(
    date_from: datetime = BACKFILL_START_DEFAULT,
    date_to: datetime | None = None,
) -> int:
    """Fetch weather history + 7-day forecast and upsert records."""
    end_at = date_to or datetime.now(timezone.utc)
    async with httpx.AsyncClient() as client:
        records = await fetch_weather_backfill(client, dateTo=end_at, dateFrom=date_from)
    logger.info("[weather] %d records received from Open-Meteo", len(records))
    saved = _save_weather_list(records)
    logger.info("[weather] refresh : %d records saved", saved)
    return saved


async def fetch_next_pn():
    """Fetche le settlement period suivant le dernier enregistré (HH:15 et HH:45)."""
    logger.info("[scheduler] job_fetch_next_pn start")

    with Session(engine) as session:
        lsp: PnLatestSettlementPeriod = crud.get_latest_settlement_period(session)

    if lsp.settlement_period is None or lsp.time_from is None:
        logger.warning("[scheduler] Aucun settlement period connu en base")
        return None

    logger.info(
        "[scheduler] lsp: bmu_id=%s period=%s time_from=%s",
        lsp.bmu_id, lsp.settlement_period, lsp.time_from,
    )

    try:
        async with httpx.AsyncClient() as client:
            records = await fetch_day_pn(client, lsp.time_from + timedelta(days=1))
            records += await fetch_day_pn(client, lsp.time_from)
        _ = _save_pn_list(records)
        logger.info("[scheduler] job_fetch_next_pn : %d records saved", len(records))
    except Exception as exc:
        logger.error("[scheduler] job_fetch_next_pn failed: %s", exc, exc_info=True)
        records = None
    return records

# ---------------------------------------------------------------------------
# Jobs scheduler
# ---------------------------------------------------------------------------

async def job_fetch_next_pn() -> None:
    await fetch_next_pn()

async def job_fetch_remit() -> None:
    """Rafraîchit les REMIT actifs (HH:00)."""
    logger.info("[scheduler] job_fetch_remit start")
    try:
        await refresh_remit()
    except Exception as exc:
        logger.error("[scheduler] job_fetch_remit failed: %s", exc, exc_info=True)


async def job_fetch_weather() -> None:
    """Refresh weather history + forecast every hour."""
    logger.info("[scheduler] job_fetch_weather start")
    try:
        with Session(engine) as session:
            date_range = crud.get_weather_date_range(session)
        if date_range.latest is None:
            await refresh_weather(BACKFILL_START_DEFAULT)
        else:
            await refresh_weather(date_range.latest - timedelta(days=2))
    except Exception as exc:
        logger.error("[scheduler] job_fetch_weather failed: %s", exc, exc_info=True)


# ---------------------------------------------------------------------------
# Backfill au démarrage — conditionnel
# ---------------------------------------------------------------------------

async def run_backfill() -> None:
    """Backfill intelligent au démarrage.

    PN :
      - DB vide    → backfill complet depuis BACKFILL_START_DEFAULT jusqu'à now
      - DB peuplée → backfill partiel depuis la dernière date connue jusqu'à now
                     (comble uniquement le trou depuis le dernier arrêt)
                     L'upsert garantit qu'aucun doublon n'est créé.

    REMIT :
      - Toujours rafraîchi (les REMIT actifs changent sans prévenir).
    """
    logger.info("[startup] Backfill start")
    now = datetime.now(timezone.utc)

    # --- PN ---
    with Session(engine) as session:
        date_range = crud.get_pn_date_range(session)

    if date_range.latest is None:
        logger.info("[startup] PN — DB vide, backfill complet depuis BACKFILL_START_DEFAULT")
        # dateFrom non passé → fetch_pn_backfill utilise BACKFILL_START_DEFAULT
        backfill_kwargs: dict = {}
    else:
        logger.info(
            "[startup] PN — DB peuplée, reprise depuis latest=%s",
            date_range.latest.isoformat(),
        )
        # On repart de la dernière date connue pour combler le trou
        backfill_kwargs = {"dateFrom": date_range.latest-timedelta(days=2)} # timedelta pour securite

    try:
        async with httpx.AsyncClient() as client:
            pn_records = await fetch_pn_backfill(
                client,
                dateTo=now,
                **backfill_kwargs,
            )
        saved = _save_pn_list(pn_records)
        logger.info("[startup] PN backfill : %d records saved", saved)
    except Exception as exc:
        logger.error("[startup] PN backfill failed: %s", exc, exc_info=True)

    # --- WEATHER ---
    with Session(engine) as session:
        weather_range = crud.get_weather_date_range(session)

    if weather_range.latest is None:
        logger.info("[startup] WEATHER — empty DB, full backfill from BACKFILL_START_DEFAULT")
        weather_from = BACKFILL_START_DEFAULT
    else:
        logger.info(
            "[startup] WEATHER — populated DB, resume from latest=%s",
            weather_range.latest.isoformat(),
        )
        weather_from = weather_range.latest - timedelta(days=2)

    try:
        saved = await refresh_weather(weather_from, now)
        logger.info("[startup] WEATHER backfill : %d records saved", saved)
    except Exception as exc:
        logger.error("[startup] WEATHER backfill failed: %s", exc, exc_info=True)

    # --- REMIT : toujours rafraîchi ---
    try:
        saved = await refresh_remit()
        logger.info("[startup] REMIT refresh : %d records saved", saved)
    except Exception as exc:
        logger.error("[startup] REMIT refresh failed: %s", exc, exc_info=True)

    logger.info("[startup] Backfill complete")


# ---------------------------------------------------------------------------
# Scheduler
# ---------------------------------------------------------------------------

def create_scheduler() -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone="UTC")

    scheduler.add_job(
        job_fetch_next_pn,
        trigger=CronTrigger(minute="15,45,00,30", timezone="UTC"),
        id="fetch_next_pn",
        name="Fetch PN next settlement period",
        max_instances=1,
        misfire_grace_time=60,
    )
    scheduler.add_job(
        job_fetch_remit,
        trigger=CronTrigger(minute="0", timezone="UTC"),
        id="fetch_remit",
        name="Fetch active REMITs",
        max_instances=1,
        misfire_grace_time=120,
    )
    scheduler.add_job(
        job_fetch_weather,
        trigger=CronTrigger(minute="5", timezone="UTC"),
        id="fetch_weather",
        name="Fetch weather history + forecast",
        max_instances=1,
        misfire_grace_time=120,
    )

    return scheduler