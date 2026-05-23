# TODO : fix : the script begins one hour earlier than expected
"""Fetch near-real-time generation data from Elexon PN endpoint."""
"""
PS C:\Users\STUDOC\Downloads\Sofia_Server> & .\.venv\Scripts\python.exe -m src.generation.pn                                                                            
{
  "bmu_id": "T_HEYM11",
  "time_from": "2026-05-21T23:00:00Z",
  "time_to": "2026-05-21T23:30:00Z",
  "level_mw": 495.0,
  "source": "pn"
}{
  "bmu_id": "T_SOFOW-22",
  "time_from": "2026-05-22T14:30:00Z",
  "time_to": "2026-05-22T15:00:00Z",
  "level_mw": 0.0,
  "source": "pn"
}
PS C:\Users\STUDOC\Downloads\Sofia_Server> 
"""
from __future__ import annotations

import asyncio
import json
import logging
import sys
from datetime import datetime
import zoneinfo

import httpx

from src.utils import INSIGHTS_BASE, BMU_IDS
log = logging.getLogger(__name__)

_REQUEST_DELAY = 0.5

_UK_TZ = zoneinfo.ZoneInfo("Europe/London")


# ── Parser ────────────────────────────────────────────────────────────────────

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
    resp = await client.get(
        f"{INSIGHTS_BASE}/datasets/PN",
        params={
            "settlementDate":   date.astimezone(_UK_TZ).strftime("%Y-%m-%d"),
            "settlementPeriod": period,
            "bmUnit":           BMU_IDS,
            "format":           "json",
        },
        timeout=20.0,
    )
    resp.raise_for_status()
    return _parse_pn(resp.json().get("data", []))

async def fetch_day_pn(
        client: httpx.AsyncClient,
        date: datetime,
) -> list[dict]:
    max_period = 50 
    slots: list[dict] = []
    for period in range(1, max_period + 1):
        try:
            slots.extend(await fetch_period_pn(client, date, period))
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                break
            raise
        await asyncio.sleep(_REQUEST_DELAY)
    return slots

if __name__ == "__main__":
    import httpx
    import datetime

    async def main():
        date = datetime.datetime(2026, 5, 22, tzinfo=datetime.timezone.utc)

        async with httpx.AsyncClient() as client:
            slots = await fetch_day_pn(client, date)
        
        json.dump(slots[0], sys.stdout, indent=2, ensure_ascii=False)
        json.dump(slots[-1], sys.stdout, indent=2, ensure_ascii=False)

    asyncio.run(main())
