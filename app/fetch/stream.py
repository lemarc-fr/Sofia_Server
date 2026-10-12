"""Requêtes sur les endpoints /datasets/{X}/stream d'Elexon.

Une requête stream couvre une plage de temps entière pour tous les BMU
(~0.2 s pour 10 jours, ~1.3 s pour 6 mois), là où l'endpoint par
settlement period demande une requête par SP (50 par jour).
"""

from datetime import datetime, time, timedelta, timezone

import httpx

from app.utils import INSIGHTS_BASE, BMU_IDS, _UK_TZ

STREAM_CHUNK = timedelta(days=30)


def as_utc(dt: datetime) -> datetime:
    """Datetime aware en UTC (les datetimes naïfs de la base sont en UTC)."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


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
