import asyncio
import json
import logging
from datetime import datetime, timezone, timedelta
import httpx

from app.fetch.stream import fetch_stream, london_day_start
from app.utils import BMU_IDS, BACKFILL_START_DEFAULT

logger = logging.getLogger(__name__)

def _parse_b1610(data: list[dict]) -> list[dict]:
    slots: list[dict] = []
    for rec in data:
        bmu = rec.get("bmUnit", "")
        if bmu not in BMU_IDS:
            continue
        time_to = datetime.fromisoformat(rec["halfHourEndTime"])
        time_from = time_to - timedelta(minutes=30)
        slots.append({
            "bmu_id":    bmu,
            "time_from": time_from.isoformat(),
            "time_to":   time_to.isoformat(),
            "settlement_period": rec["settlementPeriod"],
            "quantity":  float(rec.get("quantity")),
        })
    return slots

# ── Fetchers ──────────────────────────────────────────────────────────────────

async def fetch_b1610(
        client: httpx.AsyncClient,
        time_from: datetime,
        time_to: datetime,
) -> list[dict]:
    """B1610 de tous les BMU entre time_from et time_to (UTC), via /stream."""
    data = await fetch_stream(client, "B1610", time_from, time_to)
    logger.info("[b1610] %s -> %s : %d lignes", time_from, time_to, len(data))
    return _parse_b1610(data)

async def fetch_b1610_backfill(
        client: httpx.AsyncClient,
        dateTo: datetime,
        dateFrom: datetime = BACKFILL_START_DEFAULT,
) -> list[dict]:
    slots = await fetch_b1610(client, london_day_start(dateFrom), dateTo)
    slots.sort(key=lambda x: x["bmu_id"])
    slots.sort(key=lambda x: x["time_from"])
    return slots

if __name__ == "__main__":
    import httpx

    async def main():
        date = datetime(2026, 6, 4, tzinfo=timezone.utc)

        async with httpx.AsyncClient() as client:
            slots = await fetch_b1610_backfill(client, date)
        print(json.dumps(slots[-1], indent=2))

    asyncio.run(main())
