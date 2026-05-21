# TODO : fix : the script begins one hour earlier than expected
"""Fetch near-real-time generation data from Elexon PN endpoint."""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from datetime import datetime

import httpx

from src.utils import format_iso_z, parse_iso_z, INSIGHTS_BASE, BMU_IDS, settlement_date, periods_in_day

log = logging.getLogger(__name__)

_REQUEST_DELAY = 0.5


# ── Parser ────────────────────────────────────────────────────────────────────

def _parse_pn(data: list[dict]) -> list[dict]:
    """
    Parse PN response records.

    Each record has timeFrom/timeTo/levelFrom/levelTo.
    levelTo is used as the representative value for the period.
    """
    slots: list[dict] = []
    for rec in data:
        bmu = rec.get("bmUnit", "")
        if bmu not in BMU_IDS:
            continue
        try:
            t_from = parse_iso_z(rec["timeFrom"])
            t_to   = parse_iso_z(rec["timeTo"])
        except (KeyError, ValueError):
            continue
        slots.append({
            "bmu_id":    bmu,
            "time_from": format_iso_z(t_from),
            "time_to":   format_iso_z(t_to),
            "level_mw":  float(rec.get("levelTo") or rec.get("levelFrom") or 0.0),
            "source":    "pn",
        })
    return slots


# ── Fetchers ──────────────────────────────────────────────────────────────────

async def fetch_period_pn(
        client: httpx.AsyncClient,
        date: datetime,
        period: int,
) -> list[dict]:
    """
    Fetch a single settlement period for all BMUs via the PN endpoint.

    *date* may be any datetime whose UK local date equals the desired
    settlement date — the correct settlementDate string is derived internally.
    """
    resp = await client.get(
        f"{INSIGHTS_BASE}/datasets/PN",
        params={
            "settlementDate":   settlement_date(date),  # UK local date, not UTC
            "settlementPeriod": period,
            "bmUnit":           BMU_IDS,   # httpx repeats the param automatically
            "format":           "json",
        },
        timeout=20.0,
    )
    resp.raise_for_status()
    return _parse_pn(resp.json().get("data", []))


async def fetch_day_pn(
        client: httpx.AsyncClient,
        date: datetime,
        up_to_period: int | None = None,
) -> list[dict]:
    """
    Fetch all settlement periods for *date* via the PN endpoint.

    up_to_period : if provided, only generation up to and including this period
                   (useful for today, where future periods don't exist yet).
                   Clamped to the actual number of periods in the day (46/48/50).
    """
    max_periods = periods_in_day(date)
    max_period  = min(up_to_period, max_periods) if up_to_period else max_periods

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
        date = datetime.datetime(2026, 5, 21, tzinfo=datetime.timezone.utc)

        async with httpx.AsyncClient() as client:
            slots = await fetch_day_pn(client, date)

        json.dump(slots, sys.stdout, indent=2, ensure_ascii=False)

    asyncio.run(main())
