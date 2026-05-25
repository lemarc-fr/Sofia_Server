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
from app.db.schemas import PnCreate, RemitCreate, PnLatestSettlementPeriod
from app.fetch import fetch_pn_backfill, fetch_period_pn, fetch_active_remit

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
                logger.warning("REMIT save error for %s: %s", item.get("id"), exc)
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

    next_period = lsp.settlement_period + 1
    next_time_from = lsp.time_from

    if next_period > 48:
        next_period = 1
        next_time_from = lsp.time_from + timedelta(days=1)

    logger.info("[scheduler] Fetch PN period=%d date=%s", next_period, next_time_from.isoformat())

    try:
        async with httpx.AsyncClient() as client:
            records = await fetch_period_pn(client, next_time_from, next_period)
        saved = _save_pn_list(records)
        logger.info("[scheduler] PN period=%d : %d records saved", next_period, saved)
        if records:
            logger.info(f"[scheduler] {records[-1]}")
        else:
            logger.info("[scheduler] PN period=%d : no records returned", next_period)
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

    return scheduler