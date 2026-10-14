"""UOU2T14D : puissance utilisable prévue par unité, pour chaque jour de J+2 à J+14.

Republiée toutes les heures. On garde, pour chaque (BMU, jour), la publication la
plus récente : le jour J et J+1 viennent donc des publications des jours précédents.
"""

import logging
from datetime import date, datetime

import httpx

from app.fetch.stream import fetch_stream_by_publish
from app.utils import BMU_IDS

logger = logging.getLogger(__name__)


def _parse_uou(data: list[dict]) -> list[dict]:
    latest: dict[tuple[str, date], dict] = {}
    for rec in data:
        bmu = rec.get("bmUnit", "")
        if bmu not in BMU_IDS or rec.get("outputUsable") is None:
            continue
        row = {
            "bmu_id":        bmu,
            "forecast_date": date.fromisoformat(rec["forecastDate"]),
            "output_usable": float(rec["outputUsable"]),
            "publish_time":  datetime.fromisoformat(rec["publishTime"].replace("Z", "+00:00")),
        }
        key = (bmu, row["forecast_date"])
        if key not in latest or row["publish_time"] >= latest[key]["publish_time"]:
            latest[key] = row
    return sorted(latest.values(), key=lambda r: (r["forecast_date"], r["bmu_id"]))


async def fetch_uou(
        client: httpx.AsyncClient,
        publish_from: datetime,
        publish_to: datetime,
) -> list[dict]:
    """Dernière prévision de chaque (BMU, jour) parmi les publications de la plage."""
    data = await fetch_stream_by_publish(client, "UOU2T14D", publish_from, publish_to, BMU_IDS)
    logger.debug("[uou] %s -> %s : %d lignes", publish_from, publish_to, len(data))
    return _parse_uou(data)
