import asyncio
import json
import logging
from datetime import datetime, timezone
import httpx

from app.fetch.stream import fetch_stream, london_day_start
from app.utils import BMU_IDS, BACKFILL_START_DEFAULT

logger = logging.getLogger(__name__)

def _parse_pn(data: list[dict]) -> list[dict]:
    slots: list[dict] = []
    for rec in data:
        bmu = rec.get("bmUnit", "")
        if bmu not in BMU_IDS:
            continue
        slots.append({
            "bmu_id":    bmu,
            "time_from": rec["timeFrom"],
            "time_to":   rec["timeTo"],
            "settlement_period": rec["settlementPeriod"],
            "level_mw":  float(rec.get("levelTo") or rec.get("levelFrom")),
            "source":    "pn",
        })
    return slots


# ── Fetchers ──────────────────────────────────────────────────────────────────

async def fetch_pn(
        client: httpx.AsyncClient,
        time_from: datetime,
        time_to: datetime,
) -> list[dict]:
    """PN de tous les BMU entre time_from et time_to (UTC), via /stream.

    time_to peut être dans le futur : Elexon renvoie les PN déjà publiés.
    """
    data = await fetch_stream(client, "PN", time_from, time_to)
    logger.debug("[pn] %s -> %s : %d lignes", time_from, time_to, len(data))
    return _parse_pn(data)

async def fetch_pn_backfill(
        client: httpx.AsyncClient,
        dateTo: datetime,
        dateFrom: datetime = BACKFILL_START_DEFAULT,
) -> list[dict]:
    slots = await fetch_pn(client, london_day_start(dateFrom), dateTo)
    slots.sort(key=lambda x: x["bmu_id"])
    slots.sort(key=lambda x: x["time_from"])
    return slots

if __name__ == "__main__":
    import httpx

    async def main():
        date = datetime(2026, 5, 23, tzinfo=timezone.utc)

        async with httpx.AsyncClient() as client:
            slots = await fetch_pn_backfill(client, date)
        print(json.dumps(slots[-1], indent=2))

    asyncio.run(main())
