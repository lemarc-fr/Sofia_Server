"""Requêtes sur les endpoints /datasets/{X}/stream d'Elexon.

Une requête stream couvre une plage de temps entière pour tous les BMU
(~0.2 s pour 10 jours, ~1.3 s pour 6 mois), là où l'endpoint par
settlement period demande une requête par SP (50 par jour).
"""

from datetime import datetime, time, timedelta
from typing import Optional

import httpx

from app.utils import INSIGHTS_BASE, BMU_IDS, _UK_TZ, as_utc

STREAM_CHUNK = timedelta(days=30)


def iso_utc(dt: datetime) -> str:
    """Datetime UTC explicite pour `from`/`to`.

    Une date seule est interprétée comme 00:00Z par Elexon, ce qui coupe
    les SP 1-2 (23:00-00:00 UTC) en heure d'été.
    """
    return as_utc(dt).strftime("%Y-%m-%dT%H:%MZ")


def london_day_start(dt: datetime) -> datetime:
    """Début (minuit Europe/London) du settlement day contenant `dt`."""
    return datetime.combine(as_utc(dt).astimezone(_UK_TZ).date(), time(), _UK_TZ)


async def fetch_stream(
        client: httpx.AsyncClient,
        dataset: str,
        time_from: datetime,
        time_to: datetime,
) -> list[dict]:
    """Toutes les lignes de `dataset` entre time_from et time_to (bornes incluses).

    Découpé en tranches de STREAM_CHUNK pour garder des réponses raisonnables.
    Une ligne peut apparaître deux fois à la jonction de deux tranches :
    les upserts sont idempotents.
    """
    rows: list[dict] = []
    start, time_to = as_utc(time_from), as_utc(time_to)
    while start < time_to:
        end = min(start + STREAM_CHUNK, time_to)
        resp = await client.get(
            f"{INSIGHTS_BASE}/datasets/{dataset}/stream",
            params={"from": iso_utc(start), "to": iso_utc(end), "bmUnit": BMU_IDS},
            timeout=60.0,
        )
        resp.raise_for_status()
        rows.extend(resp.json())
        start = end
    return rows


async def fetch_stream_by_settlement_date(
        client: httpx.AsyncClient,
        dataset: str,
        time_from: datetime,
        time_to: datetime,
) -> list[dict]:
    """Lignes de `dataset` des settlement days (Europe/London) couvrant time_from..time_to.

    Pour B1610 : depuis le 12/11/2026, Elexon refuse `from`/`to` sur ce stream (400
    « Either the Settlement Date fields or the Publish Date fields must be set »).
    Les jours entiers sont renvoyés, bornes incluses ; les upserts sont idempotents.
    """
    rows: list[dict] = []
    day = as_utc(time_from).astimezone(_UK_TZ).date()
    last_day = as_utc(time_to).astimezone(_UK_TZ).date()
    chunk_days = STREAM_CHUNK.days
    while day <= last_day:
        end = min(day + timedelta(days=chunk_days - 1), last_day)
        resp = await client.get(
            f"{INSIGHTS_BASE}/datasets/{dataset}/stream",
            params={"settlementDateFrom": day.isoformat(), "settlementDateTo": end.isoformat(), "bmUnit": BMU_IDS},
            timeout=60.0,
        )
        resp.raise_for_status()
        rows.extend(resp.json())
        day = end + timedelta(days=1)
    return rows


async def fetch_stream_by_publish(
        client: httpx.AsyncClient,
        dataset: str,
        publish_from: datetime,
        publish_to: datetime,
        bm_units: Optional[list[str]] = None,
) -> list[dict]:
    """Lignes de `dataset` publiées entre publish_from et publish_to.

    Pour les jeux filtrés par date de publication (UOU2T14D, AGWS) : une même
    période peut revenir dans plusieurs publications, à dédoublonner par l'appelant.
    """
    rows: list[dict] = []
    start, publish_to = as_utc(publish_from), as_utc(publish_to)
    while start < publish_to:
        end = min(start + STREAM_CHUNK, publish_to)
        params: dict = {"publishDateTimeFrom": iso_utc(start), "publishDateTimeTo": iso_utc(end)}
        if bm_units:
            params["bmUnit"] = bm_units
        resp = await client.get(f"{INSIGHTS_BASE}/datasets/{dataset}/stream", params=params, timeout=60.0)
        resp.raise_for_status()
        rows.extend(resp.json())
        start = end
    return rows
