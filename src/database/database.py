"""Async SQLite helpers for the Sofia generation data store."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import aiosqlite

from src.utils import format_iso_z

DB_PATH: str = os.environ.get(
    "SOFIA_DB_PATH", str(Path(__file__).parent / "sofia.db")
)

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS generation (
    bmu_id    TEXT NOT NULL,
    time_from TEXT NOT NULL,
    time_to   TEXT NOT NULL,
    level_mw  REAL NOT NULL DEFAULT 0.0,
    source    TEXT NOT NULL DEFAULT 'pn',
    PRIMARY KEY (bmu_id, time_from)
);
CREATE INDEX IF NOT EXISTS idx_gen_time ON generation (time_from);
"""


CREATE_REMIT_TABLE = """
CREATE TABLE IF NOT EXISTS remit_notifications (
    id                      INTEGER NOT NULL,   -- Elexon internal numeric ID
    mrid                    TEXT,
    revision_number         INTEGER,
    bmu_id                  TEXT,               -- = affectedUnit (asset_id dans l'API)
    participant_id          TEXT,
    asset_id                TEXT,               -- = assetId (ex: T_SOFOW-11)
    asset_type              TEXT,
    unavailability_type     TEXT,
    event_type              TEXT,
    message_type            TEXT,
    message_heading         TEXT,
    fuel_type               TEXT,
    normal_capacity_mw      REAL,
    available_capacity_mw   REAL,
    unavailable_capacity_mw REAL,
    event_status            TEXT,
    event_start_time        TEXT,   -- ISO-8601 UTC
    event_end_time          TEXT,   -- ISO-8601 UTC (peut être NULL)
    duration_uncertainty    TEXT,
    cause                   TEXT,
    related_information     TEXT,
    publish_time            TEXT,
    created_time            TEXT,
    outage_profile          TEXT,   -- JSON array
    raw_json                TEXT,
    PRIMARY KEY (id)
);
"""

CREATE_REMIT_INDEX = """
CREATE INDEX IF NOT EXISTS idx_remit_asset_event
    ON remit_notifications(asset_id, event_start_time, event_end_time);
"""


async def init_remit_db() -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(CREATE_REMIT_TABLE)
        await db.execute(CREATE_REMIT_INDEX)
        await db.commit()

async def init_db() -> None:
    """Create the database schema if it does not already exist."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript(_CREATE_TABLE)
        await db.commit()


async def upsert_slots(slots: list[dict]) -> None:
    """Insert or replace a list of generation slot dicts."""
    if not slots:
        return
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executemany(
            """
            INSERT OR REPLACE INTO generation (bmu_id, time_from, time_to, level_mw, source)
            VALUES (:bmu_id, :time_from, :time_to, :level_mw, :source)
            """,
            slots,
        )
        await db.commit()


async def get_latest_date() -> str | None:
    """Return the most recent time_from stored in the DB (ISO string), or None."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT MAX(time_from) FROM generation") as cur:
            row = await cur.fetchone()
    return row[0] if row else None


async def get_oldest_date() -> str | None:
    """Return the oldest time_from stored in the DB (ISO string), or None."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT MIN(time_from) FROM generation") as cur:
            row = await cur.fetchone()
    return row[0] if row else None


async def query_generation(
    from_date: str,
    to_date: str,
    bmu_ids: list[str],
) -> list[dict]:
    """
    Return aggregated generation (sum across bmu_ids) for [from_date, to_date).
    Results are ordered by time_from ascending.
    """
    placeholders = ",".join("?" * len(bmu_ids))
    sql = f"""
        SELECT time_from,
               time_to,
               SUM(level_mw) AS total_mw,
               MAX(source)   AS source
        FROM   generation
        WHERE  bmu_id   IN ({placeholders})
          AND  time_from >= ?
          AND  time_from <  ?
        GROUP  BY time_from, time_to
        ORDER  BY time_from
    """
    params = [*bmu_ids, from_date, to_date]
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(sql, params) as cur:
            rows = await cur.fetchall()
    return [dict(r) for r in rows]


async def query_records_custom(
    from_date: str,
    to_date: str,
    bmu_ids: list[str],
) -> dict:
    """
    Return peak generation statistics for a specific period and BMU selection.
    """
    placeholders = ",".join("?" * len(bmu_ids))
    sql = f"""
        SELECT time_from, SUM(level_mw) AS total_mw
        FROM   generation
        WHERE  bmu_id IN ({placeholders})
          AND  time_from >= ?
          AND  time_from <  ?
        GROUP  BY time_from
        ORDER  BY total_mw DESC
        LIMIT  1
    """
    params = [*bmu_ids, from_date, to_date]
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(sql, params) as cur:
            row = await cur.fetchone()

    return {
        "max_mw":   row["total_mw"]   if row else 0.0,
        "max_date": row["time_from"]  if row else None,
    }


async def query_records(bmu_ids: list[str]) -> dict:
    """
    Return peak generation statistics:
    - all-time maximum
    - maximum over the last 90 days
    - maximum over the last 7 days
    """
    placeholders = ",".join("?" * len(bmu_ids))
    now = datetime.now(timezone.utc)
    cutoff_90 = format_iso_z(now - timedelta(days=90))
    cutoff_7 = format_iso_z(now - timedelta(days=7))

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        async with db.execute(
            f"""
            SELECT time_from, SUM(level_mw) AS total_mw
            FROM   generation
            WHERE  bmu_id IN ({placeholders})
            GROUP  BY time_from
            ORDER  BY total_mw DESC
            LIMIT  1
            """,
            bmu_ids,
        ) as cur:
            all_time = await cur.fetchone()

        async with db.execute(
            f"""
            SELECT time_from, SUM(level_mw) AS total_mw
            FROM   generation
            WHERE  bmu_id IN ({placeholders})
              AND  time_from >= ?
            GROUP  BY time_from
            ORDER  BY total_mw DESC
            LIMIT  1
            """,
            [*bmu_ids, cutoff_90],
        ) as cur:
            days_90 = await cur.fetchone()

        async with db.execute(
            f"""
            SELECT time_from, SUM(level_mw) AS total_mw
            FROM   generation
            WHERE  bmu_id IN ({placeholders})
              AND  time_from >= ?
            GROUP  BY time_from
            ORDER  BY total_mw DESC
            LIMIT  1
            """,
            [*bmu_ids, cutoff_7],
        ) as cur:
            days_7 = await cur.fetchone()

    return {
        "all_time_max_mw":   all_time["total_mw"]   if all_time else 0.0,
        "all_time_max_date": all_time["time_from"]   if all_time else None,
        "days_90_max_mw":    days_90["total_mw"]     if days_90  else 0.0,
        "days_90_max_date":  days_90["time_from"]    if days_90  else None,
        "days_7_max_mw":     days_7["total_mw"]      if days_7   else 0.0,
        "days_7_max_date":   days_7["time_from"]     if days_7   else None,
    }

async def upsert_remit(rows: list[dict]) -> None:
    if not rows:
        return
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executemany(
            """
            INSERT OR REPLACE INTO remit_notifications (
                id, mrid, revision_number, bmu_id, participant_id,
                asset_id, asset_type, unavailability_type, event_type,
                message_type, message_heading, fuel_type,
                normal_capacity_mw, available_capacity_mw, unavailable_capacity_mw,
                event_status, event_start_time, event_end_time,
                duration_uncertainty, cause, related_information,
                publish_time, created_time, outage_profile, raw_json
            ) VALUES (
                :id, :mrid, :revision_number, :bmu_id, :participant_id,
                :asset_id, :asset_type, :unavailability_type, :event_type,
                :message_type, :message_heading, :fuel_type,
                :normal_capacity_mw, :available_capacity_mw, :unavailable_capacity_mw,
                :event_status, :event_start_time, :event_end_time,
                :duration_uncertainty, :cause, :related_information,
                :publish_time, :created_time, :outage_profile, :raw_json
            )
            """,
            rows,
        )
        await db.commit()

async def get_active_remit_for_asset(asset_id: str) -> list[dict]:
    """asset_id = format Elexon ex: T_SOFOW-11"""
    now = format_iso_z(datetime.now(timezone.utc))
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT * FROM remit_notifications
            WHERE asset_id = ?
              AND event_status NOT IN ('Dismissed', 'Inactive')
              AND (event_end_time IS NULL OR event_end_time > ?)
            ORDER BY event_start_time
            """,
            (asset_id, now),
        ) as cur:
            rows = await cur.fetchall()
    return [dict(r) for r in rows]