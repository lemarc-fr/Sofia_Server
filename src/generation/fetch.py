"""Orchestrate generation data fetching: routing, backfill, and scheduled refresh."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

import httpx
import aiosqlite

from database import DB_PATH, upsert_slots
from utils import format_iso_z, INSIGHTS_LAG_DAYS, BMU_IDS, settlement_period, _UK_TZ
from b1610 import fetch_day_b1610
from pn import fetch_day_pn

log = logging.getLogger(__name__)

BACKFILL_START = datetime(2026, 4, 1, tzinfo=timezone.utc)

_fetch_lock         = asyncio.Lock()
_backfill_running   = False


# ── Status ────────────────────────────────────────────────────────────────────

def get_status() -> dict:
    """Return a snapshot of the fetcher's current activity."""
    return {
        "backfill_running": _backfill_running,
        "fetch_locked":     _fetch_lock.locked(),
    }


# ── Routing ───────────────────────────────────────────────────────────────────

async def _fetch_day(
        client: httpx.AsyncClient,
        date: datetime,
) -> list[dict]:
    """
    Route a day's generation to the appropriate source:

    - Old days (≥ INSIGHTS_LAG_DAYS ago)  → B1610 (settled actuals)
    - Recent days (< INSIGHTS_LAG_DAYS)   → PN    (declared forecast, ~1 h lag)
    - Today                               → PN up to the current period
    """

    now   = datetime.now(timezone.utc)
    age   = (now - date).days
    today = now.astimezone(_UK_TZ).date() == date.astimezone(_UK_TZ).date()

    if age >= INSIGHTS_LAG_DAYS:
        return await fetch_day_b1610(client, date)

    if today:
        current_period = settlement_period(now)
        return await fetch_day_pn(client, date, up_to_period=current_period)

    return await fetch_day_pn(client, date)


# ── Public tasks ──────────────────────────────────────────────────────────────

async def backfill() -> None:
    """Backfill all days from BACKFILL_START up to today."""
    global _backfill_running
    async with _fetch_lock:
        _backfill_running = True
        try:
            now = datetime.now(timezone.utc)
            async with httpx.AsyncClient() as client:
                current_date = BACKFILL_START
                while current_date.date() <= now.date():
                    target_date = current_date.replace(
                        hour=0, minute=0, second=0, microsecond=0
                    )
                    day_start = format_iso_z(target_date)
                    day_end   = format_iso_z(target_date + timedelta(days=1))

                    async with aiosqlite.connect(DB_PATH) as db:
                        async with db.execute(
                            "SELECT count(DISTINCT bmu_id) FROM generation"
                            " WHERE time_from >= ? AND time_from < ?",
                            (day_start, day_end),
                        ) as cur:
                            row = await cur.fetchone()
                            bmu_count = row[0] if row else 0

                    if bmu_count < len(BMU_IDS):
                        log.info(
                            "Backfill: fetching %s (only %d/%d BMUs found)",
                            target_date.date(), bmu_count, len(BMU_IDS),
                        )
                        try:
                            slots = await _fetch_day(client, target_date)
                            await upsert_slots(slots)
                        except Exception as exc:
                            log.warning("Backfill skip %s: %r", target_date.date(), exc)

                    current_date += timedelta(days=1)
            log.info("Backfill complete")
        finally:
            _backfill_running = False


async def refresh() -> None:
    """
    Refresh the last 7 days (PN) and re-settle the 3 days at the B1610 boundary.

    Skipped silently if a backfill is already running.
    """
    if _fetch_lock.locked():
        log.info("Refresh skipped — backfill running")
        return

    async with _fetch_lock:
        log.info("Running scheduled refresh")
        now = datetime.now(timezone.utc)
        async with httpx.AsyncClient() as client:
            # Recent days → PN
            for i in range(INSIGHTS_LAG_DAYS):
                target = now - timedelta(days=i)
                try:
                    slots = await _fetch_day(client, target)
                    await upsert_slots(slots)
                except (httpx.HTTPError, httpx.TimeoutException, OSError) as exc:
                    log.warning("Refresh skip %s: %s", target.date(), exc)
                except Exception as exc:
                    log.error("Unexpected refresh error %s: %r", target.date(), exc)

            # Boundary days → re-settle with B1610 if now available
            for i in range(INSIGHTS_LAG_DAYS, INSIGHTS_LAG_DAYS + 3):
                target = now - timedelta(days=i)
                try:
                    slots = await fetch_day_b1610(client, target)
                    await upsert_slots(slots)
                except (httpx.HTTPError, httpx.TimeoutException, OSError) as exc:
                    log.warning("Re-settle skip %s: %s", target.date(), exc)
        log.info("Refresh complete")