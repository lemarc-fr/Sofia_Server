import asyncio
import json
import logging
from datetime import datetime, timezone, timedelta
import httpx

from app.utils import INSIGHTS_BASE, BMU_IDS, BACKFILL_START_DEFAULT, _UK_TZ

_REQUEST_DELAY = 0.5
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

async def fetch_period_b1610(
        client: httpx.AsyncClient,
        date: datetime,
        period: int,
) -> list[dict]:
    params={
            "settlementDate":   date.astimezone(_UK_TZ).strftime("%Y-%m-%d"),
            "settlementPeriod": period,
            "bmUnit":           BMU_IDS,
            "format":           "json",
        }
    resp = await client.get(
        f"{INSIGHTS_BASE}/datasets/B1610",
        params=params,
        timeout=20.0,
    )
    resp.raise_for_status()
    payload = resp.json()
    data = payload.get("data", [])
    print(f"{params} -> {len(data)} ({resp.status_code})")
    return _parse_b1610(data)

async def fetch_day_b1610(
        client: httpx.AsyncClient,
        date: datetime,
        periodFrom:int = 1
) -> list[dict]:
    max_period = 50 
    slots: list[dict] = []
    for period in range(periodFrom, max_period + 1):
        try:
            slots.extend(await fetch_period_b1610(client, date, period))
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                break
            raise
        await asyncio.sleep(_REQUEST_DELAY)
    return slots

async def fetch_large_b1610(
        client: httpx.AsyncClient,
        dateFrom: datetime,
        dateTo: datetime,
    ):
    params = {
        "from": dateFrom.astimezone(_UK_TZ).strftime("%Y-%m-%d"),
        "to": dateTo.astimezone(_UK_TZ).strftime("%Y-%m-%d"),
        "bmUnit": BMU_IDS,
    }
    resp = await client.get(
        f"{INSIGHTS_BASE}/datasets/B1610/stream",
        params=params,
        timeout=20.0,
    )
    return _parse_b1610(resp.json())

async def fetch_b1610_backfill(
        client: httpx.AsyncClient,
        dateTo: datetime,
        dateFrom: datetime = BACKFILL_START_DEFAULT,
) -> list[dict]:
    slots: list[dict] = []
    slots.extend(await fetch_day_b1610(client, dateFrom, 3))
    slots.extend(await fetch_large_b1610(client, dateFrom, dateTo))
    slots.extend(await fetch_day_b1610(client, dateTo))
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
