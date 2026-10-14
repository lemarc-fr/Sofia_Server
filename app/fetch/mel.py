"""MEL (Maximum Export Limit) : puissance maximale que chaque unité peut exporter.

Déclarée par l'exploitant à NESO et republiée dès qu'une partie des turbines ou de
la liaison d'export devient indisponible (ou revient). Même format que le PN : des
segments [timeFrom, timeTo] de levelFrom à levelTo, publiés jusqu'à la gate closure.
"""

import logging
from datetime import datetime

import httpx

from app.fetch.pn import parse_levels
from app.fetch.stream import fetch_stream, london_day_start
from app.utils import BACKFILL_START_DEFAULT

logger = logging.getLogger(__name__)


async def fetch_mel(
        client: httpx.AsyncClient,
        time_from: datetime,
        time_to: datetime,
) -> list[dict]:
    """MEL de tous les BMU entre time_from et time_to (UTC), moyenné par settlement period."""
    data = await fetch_stream(client, "MELS", time_from, time_to)
    logger.debug("[mel] %s -> %s : %d lignes", time_from, time_to, len(data))
    return parse_levels(data, since=time_from)


async def fetch_mel_backfill(
        client: httpx.AsyncClient,
        dateTo: datetime,
        dateFrom: datetime = BACKFILL_START_DEFAULT,
) -> list[dict]:
    slots = await fetch_mel(client, london_day_start(dateFrom), dateTo)
    slots.sort(key=lambda x: (x["time_from"], x["bmu_id"]))
    return slots
