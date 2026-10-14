"""AGWS : production éolienne (en mer, terrestre) et solaire de toute la Grande-Bretagne.

Une valeur par type et par settlement period, en MW, publiée environ 2 h 30 après le
début de la demi-heure. Ce n'est pas propre à Sofia : sert de contexte national.
"""

import logging
from datetime import datetime

import httpx

from app.fetch.stream import fetch_stream_by_publish

logger = logging.getLogger(__name__)

AGWS_TYPES = ("Wind Offshore", "Wind Onshore", "Solar")


def _parse_agws(data: list[dict]) -> list[dict]:
    latest: dict[tuple[datetime, str], dict] = {}
    for rec in data:
        psr_type = rec.get("psrType", "")
        if psr_type not in AGWS_TYPES or rec.get("quantity") is None:
            continue
        row = {
            "time_from":    datetime.fromisoformat(rec["startTime"].replace("Z", "+00:00")),
            "psr_type":     psr_type,
            "quantity":     float(rec["quantity"]),
            "publish_time": datetime.fromisoformat(rec["publishTime"].replace("Z", "+00:00")),
        }
        key = (row["time_from"], psr_type)
        if key not in latest or row["publish_time"] >= latest[key]["publish_time"]:
            latest[key] = row
    return sorted(latest.values(), key=lambda r: (r["time_from"], r["psr_type"]))


async def fetch_agws(
        client: httpx.AsyncClient,
        publish_from: datetime,
        publish_to: datetime,
) -> list[dict]:
    """Valeurs publiées entre publish_from et publish_to (dernière révision de chaque période)."""
    data = await fetch_stream_by_publish(client, "AGWS", publish_from, publish_to)
    logger.debug("[agws] %s -> %s : %d lignes", publish_from, publish_to, len(data))
    return _parse_agws(data)
