"""Tâches périodiques et backfill au démarrage.

Sur le Raspberry Pi : run_backfill au démarrage, puis APScheduler (create_scheduler).
Sur Vercel : collect(), appelée toutes les 30 min (app/serverless.py).
"""

import logging
from datetime import datetime, timezone, timedelta
from typing import Optional

import httpx
from sqlmodel import Session

from app.db.database import engine
from app.db import crud
from app.db.schemas import PnCreate, RemitCreate, PnLatestSettlementPeriod, WeatherCreate, B1610Create, \
    B1610LatestSettlementPeriod, MelCreate, UouCreate, AgwsCreate
from app.fetch import (
    fetch_pn, fetch_pn_backfill, fetch_b1610, fetch_b1610_backfill,
    fetch_active_remit, fetch_weather_backfill,
    fetch_mel, fetch_mel_backfill, fetch_uou, fetch_agws,
)
from app.fetch.weather import fetch_weather_forecast
from app.utils import BACKFILL_START_DEFAULT

logger = logging.getLogger(__name__)

# Fenêtres re-téléchargées à chaque job, en amont du dernier point en base :
# les PN peuvent être resoumis jusqu'à la gate closure, les B1610 révisés
# par les settlement runs suivants (II -> SF -> R1...).
PN_REFETCH = timedelta(days=1)
B1610_REFETCH = timedelta(days=3)
# Les PN sont publiés en avance (~1 h) : on demande jusqu'à J+1.
PN_LOOKAHEAD = timedelta(days=1)
# MEL : même publication que le PN.
MEL_REFETCH = timedelta(days=1)
# UOU2T14D couvre J+2 à J+14 : les publications des 3 derniers jours donnent aussi J et J+1.
UOU_BACKFILL = timedelta(days=3)
UOU_REFETCH = timedelta(hours=3)
# AGWS : publié ~2 h 30 après chaque demi-heure, parfois révisé.
AGWS_REFETCH = timedelta(days=1)

# ---------------------------------------------------------------------------
# Helpers : persistance en base
# ---------------------------------------------------------------------------

def _validate(records: list[dict], schema, label: str) -> list:
    items = []
    for item in records:
        try:
            items.append(schema(**item))
        except Exception as exc:
            logger.warning("%s invalid record %s: %s", label, item, exc)
    return items

def _save_pn_list(records: list[dict]) -> int:
    items = _validate(records, PnCreate, "PN")
    with Session(engine) as session:
        return crud.upsert_pn_bulk(session, items)

def _save_b1610_list(records: list[dict]) -> int:
    items = _validate(records, B1610Create, "B1610")
    with Session(engine) as session:
        return crud.upsert_b1610_bulk(session, items)

def _save_remit_list(records: list[dict]) -> int:
    saved = 0
    with Session(engine) as session:
        for item in records:
            try:
                crud.insert_remit(session, RemitCreate(**item))
                saved += 1
            except Exception as exc:
                session.rollback()  # sinon Postgres refuse aussi les avis suivants
                logger.warning("REMIT save error for %s: %s", item.get("id"), exc)
    return saved


def _save_weather_list(records: list[dict]) -> int:
    items = _validate(records, WeatherCreate, "WEATHER")
    with Session(engine) as session:
        return crud.upsert_weather_bulk(session, items)

def _save_mel_list(records: list[dict]) -> int:
    items = _validate(records, MelCreate, "MEL")
    with Session(engine) as session:
        return crud.upsert_mel_bulk(session, items)

def _save_uou_list(records: list[dict]) -> int:
    items = _validate(records, UouCreate, "UOU2T14D")
    with Session(engine) as session:
        return crud.upsert_uou_bulk(session, items)

def _save_agws_list(records: list[dict]) -> int:
    items = _validate(records, AgwsCreate, "AGWS")
    with Session(engine) as session:
        return crud.upsert_agws_bulk(session, items)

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
) -> int:
    """Fetch weather history + 7-day forecast and upsert records."""
    async with httpx.AsyncClient() as client:
        records = await fetch_weather_forecast(client)
    logger.info("[weather] %d records received from Open-Meteo", len(records))
    saved = _save_weather_list(records)
    logger.info("[weather] refresh : %d records saved", saved)
    return saved


def _refetch_start(time_from: Optional[datetime], margin: timedelta) -> datetime:
    """Début de la fenêtre à re-télécharger (time_from en base est naïf, en UTC)."""
    if time_from is None:
        return BACKFILL_START_DEFAULT
    return time_from.replace(tzinfo=timezone.utc) - margin


async def fetch_next_pn():
    """Re-télécharge les PN depuis la veille du dernier point en base jusqu'à J+1."""
    logger.info("[scheduler] job_fetch_next_pn start")

    with Session(engine) as session:
        lsp: PnLatestSettlementPeriod = crud.get_latest_settlement_period(session)

    logger.info(
        "[scheduler] lsp: bmu_id=%s period=%s time_from=%s",
        lsp.bmu_id, lsp.settlement_period, lsp.time_from,
    )

    try:
        async with httpx.AsyncClient() as client:
            records = await fetch_pn(
                client,
                _refetch_start(lsp.time_from, PN_REFETCH),
                datetime.now(timezone.utc) + PN_LOOKAHEAD,
            )
        saved = _save_pn_list(records)
        logger.info("[scheduler] job_fetch_next_pn : %d records saved", saved)
    except Exception as exc:
        logger.error("[scheduler] job_fetch_next_pn failed: %s", exc, exc_info=True)
        records = None
    return records

async def fetch_next_b1610():
    """Re-télécharge les B1610 depuis 3 jours avant le dernier point en base jusqu'à maintenant.

    Une seule requête /stream : tous les jours publiés entre-temps sont
    sauvegardés, même si Elexon en publie plusieurs d'un coup.
    """
    logger.info("[scheduler] job_fetch_next_b1610 start")

    with Session(engine) as session:
        lsp: B1610LatestSettlementPeriod = crud.get_latest_settlement_period_b1610(session)

    logger.info(
        "[scheduler_b1610] lsp: bmu_id=%s period=%s time_from=%s",
        lsp.bmu_id, lsp.settlement_period, lsp.time_from,
    )

    try:
        async with httpx.AsyncClient() as client:
            records = await fetch_b1610(
                client,
                _refetch_start(lsp.time_from, B1610_REFETCH),
                datetime.now(timezone.utc),
            )
        saved = _save_b1610_list(records)
        logger.info("[scheduler] job_fetch_next_b1610 : %d records saved", saved)
    except Exception as exc:
        logger.error("[scheduler] job_fetch_next_b1610 failed: %s", exc, exc_info=True)
        records = None
    return records

async def fetch_next_mel() -> Optional[int]:
    """Re-télécharge les MEL depuis la veille du dernier point en base jusqu'à J+1."""
    with Session(engine) as session:
        latest = crud.get_latest_mel_time(session)
    try:
        async with httpx.AsyncClient() as client:
            records = await fetch_mel(
                client,
                _refetch_start(latest, MEL_REFETCH),
                datetime.now(timezone.utc) + PN_LOOKAHEAD,
            )
        saved = _save_mel_list(records)
        logger.info("[scheduler] job_fetch_next_mel : %d records saved", saved)
        return saved
    except Exception as exc:
        logger.error("[scheduler] job_fetch_next_mel failed: %s", exc, exc_info=True)
        return None


async def refresh_uou(window: timedelta = UOU_REFETCH) -> int:
    """Dernières prévisions UOU2T14D publiées pendant `window`."""
    now = datetime.now(timezone.utc)
    async with httpx.AsyncClient() as client:
        records = await fetch_uou(client, now - window, now)
    saved = _save_uou_list(records)
    logger.info("[uou] refresh : %d records saved", saved)
    return saved


async def refresh_agws(since: Optional[datetime] = None) -> int:
    """Valeurs AGWS publiées depuis `since` (par défaut : les dernières 24 h)."""
    now = datetime.now(timezone.utc)
    async with httpx.AsyncClient() as client:
        records = await fetch_agws(client, since or now - AGWS_REFETCH, now)
    saved = _save_agws_list(records)
    logger.info("[agws] refresh : %d records saved", saved)
    return saved


async def catch_up_agws() -> int:
    """AGWS depuis la dernière publication en base (ou le début)."""
    with Session(engine) as session:
        latest = crud.get_latest_agws_publish(session)
    return await refresh_agws(_refetch_start(latest, AGWS_REFETCH))


async def resync_b1610() -> int:
    """Re-télécharge tous les B1610 : comble les trous et récupère les révisions tardives."""
    async with httpx.AsyncClient() as client:
        records = await fetch_b1610_backfill(client, dateTo=datetime.now(timezone.utc))
    return _save_b1610_list(records)

# ---------------------------------------------------------------------------
# Jobs scheduler
# ---------------------------------------------------------------------------

async def job_fetch_next_pn() -> None:
    await fetch_next_pn()

async def job_fetch_next_b1610() -> None:
    await fetch_next_b1610()

async def job_fetch_next_mel() -> None:
    await fetch_next_mel()

async def job_fetch_uou() -> None:
    """Rafraîchit les prévisions UOU2T14D (republiées toutes les heures)."""
    try:
        await refresh_uou()
    except Exception as exc:
        logger.error("[scheduler] job_fetch_uou failed: %s", exc, exc_info=True)

async def job_fetch_agws() -> None:
    """Rafraîchit l'éolien et le solaire nationaux (publiés toutes les 30 min)."""
    try:
        await refresh_agws()
    except Exception as exc:
        logger.error("[scheduler] job_fetch_agws failed: %s", exc, exc_info=True)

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
        await refresh_weather()
    except Exception as exc:
        logger.error("[scheduler] job_fetch_weather failed: %s", exc, exc_info=True)


# ---------------------------------------------------------------------------
# Collecte sans processus permanent (Vercel)
# ---------------------------------------------------------------------------

async def collect(now: Optional[datetime] = None) -> dict[str, Optional[int]]:
    """Un passage de collecte : {jeu de données: lignes reçues, ou None en cas d'échec}.

    Tout tient dans un seul passage pour ne réveiller Neon qu'une fois. Appelée à :00 et :30
    avec jusqu'à 15 min de retard (plan gratuit de Vercel) : le passage de la première
    demi-heure fait aussi les tâches horaires. Chaque fetch repart du dernier point en base,
    un passage manqué est donc rattrapé par le suivant.
    """
    now = now or datetime.now(timezone.utc)

    async def pn():
        records = await fetch_next_pn()
        return None if records is None else len(records)

    async def b1610():
        records = await fetch_next_b1610()
        return None if records is None else len(records)

    jobs = {"pn": pn, "mel": fetch_next_mel, "agws": catch_up_agws}
    if now.minute < 30:
        jobs |= {"b1610": b1610, "remit": refresh_remit, "weather": refresh_weather, "uou2t14d": refresh_uou}
        # Le Raspberry Pi le fait à chaque démarrage ; ici, le dimanche à 3 h UTC.
        if now.weekday() == 6 and now.hour == 3:
            jobs["b1610"] = resync_b1610

    saved: dict[str, Optional[int]] = {}
    for name, job in jobs.items():
        try:
            saved[name] = await job()
        except Exception as exc:
            logger.error("[collect] %s failed: %s", name, exc, exc_info=True)
            saved[name] = None
    logger.info("[collect] %s", saved)
    return saved


# ---------------------------------------------------------------------------
# Backfill au démarrage — conditionnel
# ---------------------------------------------------------------------------

async def run_backfill() -> None:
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
                dateTo=now + PN_LOOKAHEAD,
                **backfill_kwargs,
            )
        saved = _save_pn_list(pn_records)
        logger.info("[startup] PN backfill : %d records saved", saved)
    except Exception as exc:
        logger.error("[startup] PN backfill failed: %s", exc, exc_info=True)

    # --- WEATHER ---
    try:
        async with httpx.AsyncClient() as client:
            records = await fetch_weather_backfill(client, now)
        saved = _save_weather_list(records)
        logger.info("[startup] WEATHER backfill : %d records saved", saved)
    except Exception as exc:
        logger.error("[startup] WEATHER backfill failed: %s", exc, exc_info=True)

    # --- REMIT : toujours rafraîchi ---
    try:
        saved = await refresh_remit()
        logger.info("[startup] REMIT refresh : %d records saved", saved)
    except Exception as exc:
        logger.error("[startup] REMIT refresh failed: %s", exc, exc_info=True)

    # --- B1610 : resynchronisation complète ---
    # Quelques requêtes /stream et un upsert en lot (quelques secondes) :
    # comble les trous éventuels et récupère les révisions des settlement runs.
    try:
        saved = await resync_b1610()
        logger.info("[startup] B1610 backfill : %d records saved", saved)
    except Exception as exc:
        logger.error("[startup] B1610 backfill failed: %s", exc, exc_info=True)

    # --- MEL : comme le PN, depuis le dernier point en base (ou le début) ---
    with Session(engine) as session:
        latest_mel = crud.get_latest_mel_time(session)
    try:
        mel_kwargs: dict = {}
        if latest_mel is not None:
            mel_kwargs = {"dateFrom": latest_mel.replace(tzinfo=timezone.utc) - timedelta(days=2)}
        async with httpx.AsyncClient() as client:
            mel_records = await fetch_mel_backfill(client, dateTo=now + PN_LOOKAHEAD, **mel_kwargs)
        saved = _save_mel_list(mel_records)
        logger.info("[startup] MEL backfill : %d records saved", saved)
    except Exception as exc:
        logger.error("[startup] MEL backfill failed: %s", exc, exc_info=True)

    # --- UOU2T14D : publications des 3 derniers jours (J et J+1 compris) ---
    try:
        saved = await refresh_uou(UOU_BACKFILL)
        logger.info("[startup] UOU2T14D backfill : %d records saved", saved)
    except Exception as exc:
        logger.error("[startup] UOU2T14D backfill failed: %s", exc, exc_info=True)

    # --- AGWS : depuis la dernière publication en base (ou le début) ---
    try:
        saved = await catch_up_agws()
        logger.info("[startup] AGWS backfill : %d records saved", saved)
    except Exception as exc:
        logger.error("[startup] AGWS backfill failed: %s", exc, exc_info=True)

    logger.info("[startup] Backfill complete")


# ---------------------------------------------------------------------------
# Scheduler
# ---------------------------------------------------------------------------

def create_scheduler():
    from apscheduler.schedulers.asyncio import AsyncIOScheduler
    from apscheduler.triggers.cron import CronTrigger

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
    scheduler.add_job(
        job_fetch_next_b1610,
        trigger=CronTrigger(minute="15,45,00,30", timezone="UTC"),
        id="fetch_next_b1610",
        name="Fetch B1610 next settlement period",
        max_instances=1,
        misfire_grace_time=60,
    )

    scheduler.add_job(
        job_fetch_next_mel,
        trigger=CronTrigger(minute="15,45,00,30", timezone="UTC"),
        id="fetch_next_mel",
        name="Fetch MEL next settlement period",
        max_instances=1,
        misfire_grace_time=60,
    )
    scheduler.add_job(
        job_fetch_uou,
        trigger=CronTrigger(minute="10", timezone="UTC"),
        id="fetch_uou",
        name="Fetch UOU2T14D latest forecast",
        max_instances=1,
        misfire_grace_time=120,
    )
    scheduler.add_job(
        job_fetch_agws,
        trigger=CronTrigger(minute="5,35", timezone="UTC"),
        id="fetch_agws",
        name="Fetch AGWS national wind and solar",
        max_instances=1,
        misfire_grace_time=120,
    )

    return scheduler