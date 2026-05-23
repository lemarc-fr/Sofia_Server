"""Sofia Wind Farm — FastAPI server.

Endpoints
---------
GET /health           Basic liveness and data freshness info.
GET /latest-date      Date range of stored data (oldest / latest / total_days).
GET /generation       Aggregated generation for a date range and BMU selection.
GET /records          Peak generation statistics (all-time, 90-day, 7-day).
"""

from __future__ import annotations

import asyncio
import base64
import io
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import matplotlib.pyplot as plt
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from app.database.database import init_db, get_latest_date, get_oldest_date, query_generation, query_records, \
    query_records_custom
from app.generation.fetch import backfill, get_status
from app.remit.remit import init_remit_db, refresh_remit, get_active_remit_for_asset
from utils import format_iso_z, parse_iso_z, BMU_IDS


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
)
log = logging.getLogger(__name__)

# Use non-interactive backend for matplotlib
plt.switch_backend("Agg")

_scheduler = AsyncIOScheduler()


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    await init_db()
    # Start backfill in the background so the server responds immediately.
    asyncio.create_task(backfill())
    await init_remit_db()
    asyncio.create_task(refresh_remit())

    _scheduler.add_job(
        refresh_remit,
        "interval",
        hours=1,
        id="refresh_remit",
    )
    # 1. Daily settlement update: Replace PN with B1610 (once a day)
    _scheduler.add_job(
        daily_settlement_update,
        "cron",
        hour=2,
        minute=0,
        id="daily_settlement_update",
    )

    # 2. Every 30 minutes (XX:15, XX:45): Fetch latest settlement period with PN
    _scheduler.add_job(
        fetch_latest_settlement_period,
        "cron",
        minute="15,45",
        id="fetch_latest_pn",
    )

    _scheduler.start()
    yield
    _scheduler.shutdown()


app = FastAPI(
    title="Sofia Wind Farm API",
    description=(
        "Aggregated generation data for Sofia Offshore Wind Farm, "
        "cached from the Elexon BMRS API."
    ),
    version="1.0.0",
    lifespan=_lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)


# ── Routes ────────────────────────────────────────────────────────────────────


@app.get("/health", summary="Server health and data freshness")
async def health() -> dict:
    fetcher = get_status()
    if fetcher["backfill_running"]:
        status = "backfilling"
    elif fetcher["fetch_locked"]:
        status = "fetching"
    else:
        status = "ok"
    return {
        "status":           status,
        "latest_data_date": await get_latest_date(),
        "oldest_data_date": await get_oldest_date(),
        "server_time_utc":  format_iso_z(datetime.now(timezone.utc)),
    }


@app.get("/latest-date", summary="Data date range and total history depth")
async def latest_date_info() -> dict:
    """
    Returns the oldest and latest stored data timestamps plus `total_days`,
    which is used by the Android app to configure the chart slider maximum.
    """
    latest = await get_latest_date()
    oldest = await get_oldest_date()
    total_days = 0
    if latest and oldest:
        try:
            d1 = parse_iso_z(latest)
            d0 = parse_iso_z(oldest)
            total_days = max(1, int((d1 - d0).days) + 1)
        except ValueError:
            pass
    return {
        "latest_date": latest,
        "oldest_date": oldest,
        "total_days":  total_days,
    }


@app.get("/generation", summary="Aggregated generation for a date range")
async def generation(
    from_date: str = Query(
        ...,
        description="ISO 8601 start datetime (inclusive), e.g. 2026-04-01T00:00:00Z",
        examples=["2026-04-01T00:00:00Z"],
    ),
    to_date: str = Query(
        ...,
        description="ISO 8601 end datetime (exclusive), e.g. 2026-05-01T00:00:00Z",
        examples=["2026-05-01T00:00:00Z"],
    ),
    bmu_ids: list[str] = Query(
        default=BMU_IDS,
        description="BMU IDs to aggregate. Defaults to all four Sofia BMUs.",
    ),
) -> list[dict]:
    """
    Returns half-hourly aggregated generation (sum across the requested BMUs)
    for the given date range, ordered by `time_from` ascending.

    Each item has the shape:
    ```json
    { "time_from": "...", "time_to": "...", "total_mw": 450.5, "source": "b1610" }
    ```
    """
    return await query_generation(from_date, to_date, bmu_ids)


@app.get("/records", summary="Peak generation statistics")
async def records(
    bmu_ids: list[str] = Query(
        default=BMU_IDS,
        description="BMU IDs to include. Defaults to all four Sofia BMUs.",
    ),
) -> dict:
    """
    Returns the highest single 30-minute generation value (in MW) for three windows:

    - **all_time** — entire history in the database
    - **days_90**  — last 90 days
    - **days_7**   — last 7 days

    Each window returns `*_max_mw` and `*_max_date` (the timestamp of that peak).
    """
    return await query_records(bmu_ids)


@app.get("/records-custom", summary="Custom peak generation statistics")
async def records_custom(
    from_date: str = Query(
        ...,
        description="ISO 8601 start datetime (inclusive), e.g. 2026-04-01T00:00:00Z",
        examples=["2026-04-01T00:00:00Z"],
    ),
    to_date: str = Query(
        ...,
        description="ISO 8601 end datetime (exclusive), e.g. 2026-05-01T00:00:00Z",
        examples=["2026-05-01T00:00:00Z"],
    ),
    bmu_ids: list[str] = Query(
        default=BMU_IDS,
        description="BMU IDs to include. Defaults to all Sofia BMUs.",
    ),
) -> dict:
    """
    Returns the highest single 30-minute generation value (in MW) for the specified
    period and BMU selection.
    """
    return await query_records_custom(from_date, to_date, bmu_ids)


@app.get("/report", response_class=HTMLResponse, summary="Generation report with graphs")
async def report():
    """
    Generates a report containing peak records and generation graphs for
    Sofia BMUs and HEYM11 since 2026-04-01.
    """
    from_date = "2026-04-01T00:00:00Z"
    now = datetime.now(timezone.utc)
    to_date = format_iso_z(now)

    sofia_bmus = ["T_SOFOW-11", "T_SOFOW-12", "T_SOFOW-21", "T_SOFOW-22"]
    heym_bmu = ["T_HEYM11"]

    # Fetch data
    sofia_records = await query_records_custom(from_date, to_date, sofia_bmus)
    sofia_gen = await query_generation(from_date, to_date, sofia_bmus)

    heym_records = await query_records_custom(from_date, to_date, heym_bmu)
    heym_gen = await query_generation(from_date, to_date, heym_bmu)

    def get_plot_base64(generation, title, zoom_hours=None):
        if not generation:
            return None

        times = [parse_iso_z(r["time_from"]) for r in generation]
        values = [r["total_mw"] for r in generation]

        plt.figure(figsize=(10, 5))
        plt.plot(times, values, label="Generation (MW)")

        if zoom_hours:
            start_zoom = now - timedelta(hours=zoom_hours)
            plt.xlim(start_zoom, now)
            plt.title(f"{title} - Last {zoom_hours} Hours")
        else:
            plt.title(title)

        plt.xlabel("Time")
        plt.ylabel("MW")
        plt.grid(True)
        plt.legend()
        plt.tight_layout()

        buf = io.BytesIO()
        plt.savefig(buf, format="png")
        plt.close()
        buf.seek(0)
        return base64.b64encode(buf.read()).decode("utf-8")

    sofia_full_img = get_plot_base64(sofia_gen, "Sofia Wind Farm Generation")
    sofia_zoom_img = get_plot_base64(sofia_gen, "Sofia Wind Farm Generation (Zoom)", zoom_hours=48)
    heym_full_img = get_plot_base64(heym_gen, "HEYM11 Generation")
    heym_zoom_img = get_plot_base64(heym_gen, "HEYM11 Generation (Zoom)", zoom_hours=48)

    html_content = f"""
    <html>
        <head>
            <title>Sofia Generation Report</title>
            <style>
                body {{ font-family: sans-serif; margin: 20px; }}
                h1, h2 {{ color: #333; }}
                .record {{ background: #f4f4f4; padding: 10px; border-radius: 5px; margin-bottom: 20px; }}
                img {{ max-width: 100%; height: auto; border: 1px solid #ddd; margin-bottom: 20px; }}
                .container {{ display: flex; flex-wrap: wrap; gap: 20px; }}
                .section {{ flex: 1; min-width: 45%; }}
            </style>
        </head>
        <body>
            <h1>Sofia Wind Farm Generation Report</h1>
            <p>Report generated at: {now.strftime('%Y-%m-%d %H:%M:%S')} UTC</p>
            <p>Period: {from_date} to {to_date}</p>

            <div class="container">
                <div class="section">
                    <h2>Sofia Wind Farm (Aggregated)</h2>
                    <div class="record">
                        <strong>Peak Generation:</strong> {sofia_records['max_mw']:.2f} MW<br>
                        <strong>Date:</strong> {sofia_records['max_date']}
                    </div>
                    {"<img app='data:image/png;base64," + sofia_full_img + "' />" if sofia_full_img else "<p>No full data</p>"}
                    {"<img app='data:image/png;base64," + sofia_zoom_img + "' />" if sofia_zoom_img else "<p>No zoom data</p>"}
                </div>

                <div class="section">
                    <h2>HEYM11</h2>
                    <div class="record">
                        <strong>Peak Generation:</strong> {heym_records['max_mw']:.2f} MW<br>
                        <strong>Date:</strong> {heym_records['max_date']}
                    </div>
                    {"<img app='data:image/png;base64," + heym_full_img + "' />" if heym_full_img else "<p>No full data</p>"}
                    {"<img app='data:image/png;base64," + heym_zoom_img + "' />" if heym_zoom_img else "<p>No zoom data</p>"}
                </div>
            </div>
        </body>
    </html>
    """
    return HTMLResponse(content=html_content)

@app.get("/remit", summary="Active REMIT notifications for a BMU")
async def remit_notifications(
    asset_id: str = Query(
        ...,
        description="Asset ID (BMU), e.g. T_SOFOW-11",
        examples=["T_SOFOW-11"],
    ),
) -> list[dict]:
    """
    Returns active REMIT notifications (planned/unplanned outages, etc.)
    for the given asset.

    Active = `eventStatus` not Dismissed/Inactive **and** `event_end_time` in the future.

    Each item has the shape:
```json
    {
      "id": 891849,
      "asset_id": "T_SOFOW-11",
      "unavailability_type": "Planned",
      "event_status": "Active",
      "event_start_time": "2026-05-20T23:00:00Z",
      "event_end_time": "2026-05-25T06:00:00Z",
      "available_capacity_mw": 0.0,
      "normal_capacity_mw": 185.0,
      "cause": "...",
      "related_information": "..."
    }
```
    """
    if asset_id not in BMU_IDS:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail=f"Unknown asset_id. Valid values: {BMU_IDS}")
    return await get_active_remit_for_asset(asset_id)
@app.get("/remit/all", summary="Active REMIT notifications for all tracked BMUs")
async def remit_all() -> dict[str, list[dict]]:
    """
    Returns active REMIT notifications grouped by asset_id for all tracked BMUs.
    """
    result = {}
    for asset_id in BMU_IDS:
        result[asset_id] = await get_active_remit_for_asset(asset_id)
    return result


@app.get("/test_remit", response_class=HTMLResponse, summary="Simple HTML page with recent REMITs")
async def test_remit():
    """
    Displays a simple HTML page with the most recent (active) REMIT notifications
    for the 5 tracked BMU IDs.
    """
    all_remits = {}
    for bmu in BMU_IDS:
        all_remits[bmu] = await get_active_remit_for_asset(bmu)

    html_content = """
    <html>
        <head>
            <title>Sofia REMIT Notifications</title>
            <style>
                body { font-family: sans-serif; margin: 20px; line-height: 1.4; }
                h1 { color: #2c3e50; }
                h2 { color: #34495e; border-bottom: 2px solid #eee; padding-bottom: 5px; margin-top: 30px; }
                .bmu-section { margin-bottom: 20px; }
                table { width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 0.9em; }
                th, td { border: 1px solid #ddd; padding: 10px; text-align: left; vertical-align: top; }
                th { background-color: #f8f9fa; color: #333; }
                tr:nth-child(even) { background-color: #fdfdfd; }
                .no-data { color: #7f8c8d; font-style: italic; }
                .cause { font-weight: bold; display: block; margin-bottom: 5px; }
                .info { color: #666; font-size: 0.85em; }
            </style>
        </head>
        <body>
            <h1>Recent REMIT Notifications</h1>
            <p>Showing active planned and unplanned outages for tracked assets.</p>
    """

    for bmu, remits in all_remits.items():
        html_content += f"<div class='bmu-section'><h2>{bmu}</h2>"
        if not remits:
            html_content += "<p class='no-data'>No active REMIT notifications found for this asset.</p>"
        else:
            html_content += """
            <table>
                <thead>
                    <tr>
                        <th>ID</th>
                        <th>Type</th>
                        <th>Event Window (UTC)</th>
                        <th>Capacity (Avail/Norm)</th>
                        <th>Cause & Information</th>
                    </tr>
                </thead>
                <tbody>
            """
            for r in remits:
                start = r['event_start_time']
                end = r['event_end_time'] or "Ongoing"
                html_content += f"""
                <tr>
                    <td>{r['id']}</td>
                    <td>{r['unavailability_type']}</td>
                    <td>{start}<br>to<br>{end}</td>
                    <td>{r['available_capacity_mw']} / {r['normal_capacity_mw']} MW</td>
                    <td>
                        <span class="cause">{r['cause']}</span>
                        <span class="info">{r['related_information']}</span>
                    </td>
                </tr>
                """
            html_content += "</tbody></table>"
        html_content += "</div>"

    html_content += """
        </body>
    </html>
    """
    return HTMLResponse(content=html_content)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

    """Async SQLite helpers for the Sofia generation data store."""

    from __future__ import annotations

    import os
    from datetime import datetime, timedelta, timezone
    from pathlib import Path

    import aiosqlite

    from app.utils import format_iso_z

    DB_PATH: str = os.environ.get(
        "SOFIA_DB_PATH", str(Path(__file__).parent / "sofia.db")
    )

    _CREATE_TABLE = """
                    CREATE TABLE IF NOT EXISTS generation \
                    ( \
                        bmu_id    TEXT NOT NULL, \
                        time_from TEXT NOT NULL, \
                        time_to   TEXT NOT NULL, \
                        level_mw  REAL NOT NULL DEFAULT 0.0, \
                        source    TEXT NOT NULL DEFAULT 'pn', \
                        PRIMARY KEY (bmu_id, time_from)
                    );
                    CREATE INDEX IF NOT EXISTS idx_gen_time ON generation (time_from); \
                    """

    CREATE_REMIT_TABLE = """
                         CREATE TABLE IF NOT EXISTS remit_notifications \
                         ( \
                             id                      INTEGER NOT NULL, -- Elexon internal numeric ID \
                             mrid                    TEXT, \
                             revision_number         INTEGER, \
                             bmu_id                  TEXT,             -- = affectedUnit (asset_id dans l'API) \
                             participant_id          TEXT, \
                             asset_id                TEXT,             -- = assetId (ex: T_SOFOW-11) \
                             asset_type              TEXT, \
                             unavailability_type     TEXT, \
                             event_type              TEXT, \
                             message_type            TEXT, \
                             message_heading         TEXT, \
                             fuel_type               TEXT, \
                             normal_capacity_mw      REAL, \
                             available_capacity_mw   REAL, \
                             unavailable_capacity_mw REAL, \
                             event_status            TEXT, \
                             event_start_time        TEXT,             -- ISO-8601 UTC \
                             event_end_time          TEXT,             -- ISO-8601 UTC (peut être NULL) \
                             duration_uncertainty    TEXT, \
                             cause                   TEXT, \
                             related_information     TEXT, \
                             publish_time            TEXT, \
                             created_time            TEXT, \
                             outage_profile          TEXT,             -- JSON array \
                             raw_json                TEXT, \
                             PRIMARY KEY (id)
                         ); \
                         """

    CREATE_REMIT_INDEX = """
                         CREATE INDEX IF NOT EXISTS idx_remit_asset_event
                             ON remit_notifications (asset_id, event_start_time, event_end_time); \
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
            "max_mw": row["total_mw"] if row else 0.0,
            "max_date": row["time_from"] if row else None,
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
            "all_time_max_mw": all_time["total_mw"] if all_time else 0.0,
            "all_time_max_date": all_time["time_from"] if all_time else None,
            "days_90_max_mw": days_90["total_mw"] if days_90 else 0.0,
            "days_90_max_date": days_90["time_from"] if days_90 else None,
            "days_7_max_mw": days_7["total_mw"] if days_7 else 0.0,
            "days_7_max_date": days_7["time_from"] if days_7 else None,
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
                    SELECT *
                    FROM remit_notifications
                    WHERE asset_id = ?
                      AND event_status NOT IN ('Dismissed', 'Inactive')
                      AND (event_end_time IS NULL OR event_end_time > ?)
                    ORDER BY event_start_time
                    """,
                    (asset_id, now),
            ) as cur:
                rows = await cur.fetchall()
        return [dict(r) for r in rows]