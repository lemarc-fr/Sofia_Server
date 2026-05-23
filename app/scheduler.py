"""Tâches périodiques et backfill au démarrage.

Dépendance : pip install apscheduler httpx

APScheduler v3 (AsyncIOScheduler) tourne dans le même event loop que FastAPI.
Les tâches sont enregistrées dans le lifespan et stoppées proprement à l'arrêt.
"""

import logging
from datetime import datetime, timezone

import httpx
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlmodel import Session

from app.db.database import engine
from app.db import crud
from app.db.schemas import PnCreate, RemitCreate
from app.fetch import fetch_pn_backfill, fetch_period_pn, fetch_active_remit

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers : persistance en base
# ---------------------------------------------------------------------------

def _save_pn_list(records: list[dict]) -> int:
    """Valide et upsert une liste de dicts PN. Retourne le nombre sauvegardés."""
    saved = 0
    with Session(engine) as session:
        for item in records:
            try:
                pn = PnCreate(**item)
                crud.upsert_pn(session, pn)
                saved += 1
            except Exception as exc:
                logger.warning("PN validation/save error for %s: %s", item.get("bmu_id"), exc)
    return saved


def _save_remit_list(records: list[dict]) -> int:
    """Valide et upsert une liste de dicts REMIT. Retourne le nombre sauvegardés."""
    saved = 0
    with Session(engine) as session:
        for item in records:
            try:
                remit = RemitCreate(**item)
                crud.insert_remit(session, remit)
                saved += 1
            except Exception as exc:
                logger.warning("REMIT validation/save error for %s: %s", item.get("id"), exc)
    return saved


# ---------------------------------------------------------------------------
# Tâche : fetch PN du dernier period + 1
# ---------------------------------------------------------------------------

async def job_fetch_next_pn() -> None:
    """Fetche le settlement period suivant le dernier enregistré.

    Schedulé à HH:15 et HH:45 (quart et moins le quart).
    """
    logger.info("[scheduler] job_fetch_next_pn start")

    with Session(engine) as session:
        lsp = crud.get_latest_settlement_period(session)

    if lsp.settlement_period is None or lsp.time_from is None:
        logger.warning("[scheduler] Pas de settlement period connu, backfill non encore effectué ?")
        return

    next_period = lsp.settlement_period + 1
    # La date de référence est celle du dernier enregistrement
    reference_date = lsp.time_from

    logger.info(
        "[scheduler] Fetch PN period=%d date=%s",
        next_period,
        reference_date.isoformat(),
    )

    try:
        async with httpx.AsyncClient() as client:
            records = await fetch_period_pn(client, reference_date, next_period)

        saved = _save_pn_list(records)
        logger.info("[scheduler] PN period=%d : %d records saved", next_period, saved)

    except Exception as exc:
        logger.error("[scheduler] job_fetch_next_pn failed: %s", exc, exc_info=True)


# ---------------------------------------------------------------------------
# Tâche : fetch REMIT actifs
# ---------------------------------------------------------------------------

async def job_fetch_remit() -> None:
    """Fetche et rafraîchit tous les REMIT actifs.

    Schedulé toutes les heures à HH:00.
    """
    logger.info("[scheduler] job_fetch_remit start")

    try:
        records = await fetch_active_remit()
        saved = _save_remit_list(records)
        logger.info("[scheduler] REMIT : %d records saved", saved)

    except Exception as exc:
        logger.error("[scheduler] job_fetch_remit failed: %s", exc, exc_info=True)


# ---------------------------------------------------------------------------
# Backfill au démarrage
# ---------------------------------------------------------------------------

async def run_backfill() -> None:
    """Remplit la DB avec l'historique PN et les REMIT actifs.

    Appelé une seule fois dans le lifespan FastAPI, avant le démarrage
    du scheduler. Les erreurs sont loguées mais n'empêchent pas le
    démarrage de l'application.
    """
    logger.info("[startup] Backfill start")
    now = datetime.now(timezone.utc)

    # --- PN backfill ---
    try:
        async with httpx.AsyncClient() as client:
            pn_records = await fetch_pn_backfill(client, dateTo=now)

        saved = _save_pn_list(pn_records)
        logger.info("[startup] PN backfill : %d records saved", saved)

    except Exception as exc:
        logger.error("[startup] PN backfill failed: %s", exc, exc_info=True)

    # --- REMIT backfill ---
    try:
        remit_records = await fetch_active_remit()
        saved = _save_remit_list(remit_records)
        logger.info("[startup] REMIT backfill : %d records saved", saved)

    except Exception as exc:
        logger.error("[startup] REMIT backfill failed: %s", exc, exc_info=True)

    logger.info("[startup] Backfill complete")


# ---------------------------------------------------------------------------
# Création et configuration du scheduler
# ---------------------------------------------------------------------------

def create_scheduler() -> AsyncIOScheduler:
    """Crée le scheduler avec les deux jobs configurés.

    Jobs :
      - job_fetch_next_pn  : cron HH:15 et HH:45 (chaque heure)
      - job_fetch_remit    : cron HH:00 (chaque heure)
    """
    scheduler = AsyncIOScheduler(timezone="UTC")

    # À HH:15 et HH:45 — quart et moins le quart de chaque heure
    scheduler.add_job(
        job_fetch_next_pn,
        trigger=CronTrigger(minute="15,45", timezone="UTC"),
        id="fetch_next_pn",
        name="Fetch PN next settlement period",
        max_instances=1,          # évite les exécutions parallèles si une traîne
        misfire_grace_time=60,    # tolère 60s de retard avant d'abandonner
    )

    # À HH:00 — toutes les heures
    scheduler.add_job(
        job_fetch_remit,
        trigger=CronTrigger(minute="0", timezone="UTC"),
        id="fetch_remit",
        name="Fetch active REMITs",
        max_instances=1,
        misfire_grace_time=120,
    )

    return scheduler