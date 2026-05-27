"""
Model :
[
    {
      "bmu_id": "T_SOFOW-22",
      "time_from": "2026-05-23T20:00:00Z",
      "time_to": "2026-05-23T20:30:00Z",
      "settlement_period": 43,
      "level_mw": 0.0,
      "source": "pn"
    },
    ...
]

"""
import logging
import asyncio
import json
import logging
from datetime import datetime, timezone
import httpx

from app.utils import INSIGHTS_BASE, BMU_IDS, BACKFILL_START_DEFAULT, _UK_TZ

_REQUEST_DELAY = 0.5
logger = logging.getLogger(__name__)

def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)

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

async def fetch_period_pn(
        client: httpx.AsyncClient,
        date: datetime,
        period: int,
) -> list[dict]:
    params={
            "settlementDate":   _as_utc(date).astimezone(_UK_TZ).strftime("%Y-%m-%d"),
            "settlementPeriod": period,
            "bmUnit":           BMU_IDS,
            "format":           "json",
        }
    resp = await client.get(
        f"{INSIGHTS_BASE}/datasets/PN",
        params=params,
        timeout=20.0,
    )
    resp.raise_for_status()
    payload = resp.json()
    data = payload.get("data", [])
    logger.info(f"{params} -> {len(data)} ({resp.status_code})")
    return _parse_pn(data)

async def fetch_day_pn(
        client: httpx.AsyncClient,
        date: datetime,
        periodFrom:int = 1
) -> list[dict]:
    max_period = 50 
    slots: list[dict] = []
    for period in range(periodFrom, max_period + 1):
        try:
            slots.extend(await fetch_period_pn(client, date, period))
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                break
            raise
        await asyncio.sleep(_REQUEST_DELAY)
    return slots

async def fetch_large_pn(
        client: httpx.AsyncClient,
        dateFrom: datetime,
        dateTo: datetime,
    ):
    params = {
        "from": _as_utc(dateFrom).astimezone(_UK_TZ).strftime("%Y-%m-%d"),
        "to": _as_utc(dateTo).astimezone(_UK_TZ).strftime("%Y-%m-%d"),
        "bmUnit": BMU_IDS,
    }
    resp = await client.get(
        f"{INSIGHTS_BASE}/datasets/PN/stream",
        params=params,
        timeout=20.0,
    )
    return _parse_pn(resp.json())

async def fetch_pn_backfill(
        client: httpx.AsyncClient,
        dateTo: datetime,
        dateFrom: datetime = BACKFILL_START_DEFAULT,
) -> list[dict]:
    slots: list[dict] = []
    slots.extend(await fetch_day_pn(client, dateFrom, 3))
    slots.extend(await fetch_large_pn(client, dateFrom, dateTo))
    slots.extend(await fetch_day_pn(client, dateTo))
    slots.sort(key=lambda x: x["bmu_id"])
    slots.sort(key=lambda x: x["time_from"])
    return slots

if __name__ == "__main__":
    import httpx
    import datetime

    async def main():
        date = datetime.datetime(2026, 5, 23, tzinfo=datetime.timezone.utc)

        async with httpx.AsyncClient() as client:
            slots = await fetch_pn_backfill(client, date)
        print(json.dumps(slots[-1], indent=2))

    asyncio.run(main())
