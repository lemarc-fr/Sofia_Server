"""Fetch settled generation data from Elexon B1610 stream endpoint."""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timedelta

import httpx

from src.utils import format_iso_z, parse_iso_z, INSIGHTS_BASE, BMU_IDS

log = logging.getLogger(__name__)

_REQUEST_DELAY = 0.5


# ── Parser ────────────────────────────────────────────────────────────────────

def _parse_insights_b1610(data: list[dict]) -> list[dict]:
    slots: list[dict] = []
    for rec in data:
        bmu = rec.get("bmUnit", "")
        if bmu not in BMU_IDS:
            continue

        # B1610 stream records have halfHourEndTime but often lack startTime.
        # We derive t_from by subtracting 30 min from halfHourEndTime.
        end_raw = rec.get("halfHourEndTime")
        if not end_raw:
            continue
        try:
            t_to   = parse_iso_z(end_raw)
            t_from = t_to - timedelta(minutes=30)
        except ValueError:
            continue

        slots.append({
            "bmu_id":    bmu,
            "time_from": format_iso_z(t_from),
            "time_to":   format_iso_z(t_to),
            "level_mw":  float(rec.get("quantity") or 0.0),
            "source":    "b1610",
        })
    return slots


# ── Fetcher ───────────────────────────────────────────────────────────────────

async def fetch_day_b1610(
        client: httpx.AsyncClient,
        date: datetime,
) -> list[dict]:
    """
    Fetch all settlement periods for *date* via the B1610/stream endpoint.

    Uses a UTC window [00:00Z, 00:00Z next day], which covers all settlement
    periods regardless of BST offset.

    Only reliable for dates older than INSIGHTS_LAG_DAYS (settled data).
    """
    t_from = format_iso_z(date.replace(hour=0, minute=0, second=0, microsecond=0))
    t_to   = format_iso_z(
        (date + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    )

    slots: list[dict] = []
    for bmu_id in BMU_IDS:
        resp = await client.get(
            f"{INSIGHTS_BASE}/datasets/B1610/stream",
            params={"from": t_from, "to": t_to, "bmUnit": bmu_id},
            timeout=30.0,
        )
        resp.raise_for_status()
        slots.extend(_parse_insights_b1610(resp.json()))
        await asyncio.sleep(_REQUEST_DELAY)
    return slots

if __name__ == "__main__":
    import httpx
    import datetime
    import asyncio

    async def main():
        async with httpx.AsyncClient() as client:
            date = datetime.datetime(2026, 4, 1)
            slots = await fetch_day_b1610(client, date)
            json.dump(slots, sys.stdout, indent=2, ensure_ascii=False)

    asyncio.run(main())