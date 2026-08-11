import base64
import html
import io
from datetime import datetime, timedelta, timezone
from typing import Optional

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse

from app.api.deps import SessionDep
from app.db import crud
from app.utils import BACKFILL_START_DEFAULT

router = APIRouter(prefix="/visual", tags=["Visualisation"])

SOFIA_BMUS = ["T_SOFOW-11", "T_SOFOW-12", "T_SOFOW-21", "T_SOFOW-22"]


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _plot_base64(
    generation: list[dict],
    title: str,
    end_time: datetime,
    zoom_hours: Optional[int] = None,
) -> str:
    filtered_generation = generation
    start_zoom = None
    if zoom_hours is not None:
        start_zoom = end_time - timedelta(hours=zoom_hours)
        filtered_generation = [
            row
            for row in generation
            if start_zoom <= _as_utc(row["time_from"]) <= end_time
        ]

    times = [row["time_from"] for row in filtered_generation]
    values = [row.get("quantity", row.get("total_mw")) for row in filtered_generation]

    plt.figure(figsize=(10, 5))
    plt.plot(times, values, label="Generation (MW)")

    if zoom_hours is not None:
        plt.xlim(start_zoom, end_time)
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


def _plot_overlay_base64(
    generation: list[dict],
    wind: list[dict],
    title: str,
    end_time: datetime,
    zoom_hours: Optional[int] = None,
) -> str:
    filtered_generation = generation
    filtered_wind = wind
    start_zoom = None
    if zoom_hours is not None:
        start_zoom = end_time - timedelta(hours=zoom_hours)
        filtered_generation = [
            row for row in generation if start_zoom <= _as_utc(row["time_from"]) <= end_time
        ]
        filtered_wind = [
            row for row in wind if start_zoom <= _as_utc(row["time_from"]) <= end_time
        ]

    g_times = [row["time_from"] for row in filtered_generation]
    g_values = [row["total_mw"] for row in filtered_generation]
    w_times = [row["time_from"] for row in filtered_wind]
    w_values = [row["wind_speed"] for row in filtered_wind]

    plt.figure(figsize=(10, 5))

    ax1 = plt.gca()
    ax2 = ax1.twinx()

    ax1.plot(g_times, g_values, label="Generation (MW)", color="tab:blue")
    ax2.plot(w_times, w_values, label="Wind speed 120m (km/h)", color="tab:orange")

    ax1.set_xlabel("Time")
    ax1.set_ylabel("Generation (MW)")
    ax2.set_ylabel("Wind speed (km/h)")

    ax1.grid(True)

    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, labels1 + labels2)

    plt.tight_layout()

    buf = io.BytesIO()
    plt.savefig(buf, format="png")
    plt.close()
    buf.seek(0)
    return base64.b64encode(buf.read()).decode("utf-8")


@router.get(
    "/pn",
    response_class=HTMLResponse,
    summary="Visualise Sofia PN generation (full + 48h zoom)",
    description=(
        "Returns an HTML report with 2 matplotlib charts for aggregated generation of "
        "the 4 Sofia BMUs (T_SOFOW-11/12/21/22): full period and recent zoom."
    ),
    responses={
        200: {
            "description": "HTML report with base64-encoded charts.",
            "content": {"text/html": {}},
        },
        400: {"description": "Invalid request (from_date > to_date)."},
        404: {"description": "No generation data available for requested period."},
        422: {
            "description": "Validation error (e.g. invalid zoom_hours) or requested to_date is too recent (beyond latest available data)."
        },
    },
)
def visualise_pn_generation(
    session: SessionDep,
    from_date: datetime = Query(
        default=BACKFILL_START_DEFAULT,
        description="Period start (UTC). Default: 2026-04-01T00:00:00Z.",
    ),
    to_date: Optional[datetime] = Query(
        default=None,
        description="Period end (UTC). Default: latest available data.",
    ),
    zoom_hours: int = Query(
        default=48,
        ge=1,
        le=168,
        description="Zoom window (hours) at end of series. Default: 48.",
    ),
):
    latest = crud.get_latest_pn_time(session, SOFIA_BMUS)
    if latest is None:
        raise HTTPException(404, "No Sofia generation data available")

    latest_utc = _as_utc(latest)
    from_utc = _as_utc(from_date)
    to_utc = _as_utc(to_date) if to_date else latest_utc

    if from_utc > to_utc:
        raise HTTPException(400, "from_date must be before or equal to to_date")

    if to_date and to_utc > latest_utc:
        raise HTTPException(
            422,
            f"Requested to_date is too recent. Latest available generation is {latest_utc.isoformat()}",
        )

    generation = crud.get_generation_series(
        session=session,
        bmu_ids=SOFIA_BMUS,
        time_from=from_utc,
        time_to=to_utc,
    )
    if not generation:
        raise HTTPException(404, "No Sofia generation data found for requested period")

    full_img = _plot_base64(generation, "Sofia Wind Farm Generation (PN)", end_time=to_utc)
    zoom_img = _plot_base64(
        generation,
        "Sofia Wind Farm Generation (Zoom)",
        end_time=to_utc,
        zoom_hours=zoom_hours,
    )

    generated_at = html.escape(datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"))
    period_from = html.escape(from_utc.isoformat())
    period_to = html.escape(to_utc.isoformat())
    zoom_hours_html = html.escape(str(zoom_hours))

    html_content = f"""
    <html>
      <head><title>Sofia PN Generation Report</title></head>
      <body>
        <h1>Sofia Wind Farm Generation (PN)</h1>
        <p>Report generated at: {generated_at} UTC</p>
        <p>BMUs: {", ".join(SOFIA_BMUS)}</p>
        <p>Period: {period_from} to {period_to}</p>

        <h2>Full period</h2>
        <img alt="Sofia full generation" src="data:image/png;base64,{full_img}" />

        <h2>Zoom: last {zoom_hours_html} hours</h2>
        <img alt="Sofia zoom generation" src="data:image/png;base64,{zoom_img}" />
      </body>
    </html>
    """
    return HTMLResponse(content=html_content)


@router.get(
    "/all",
    response_class=HTMLResponse,
    summary="Visualise Sofia generation with weather overlay",
)
def visualise_generation_and_weather(
    session: SessionDep,
    from_date: datetime = Query(
        default=BACKFILL_START_DEFAULT,
        description="Period start (UTC). Default: 2026-04-01T00:00:00Z.",
    ),
    to_date: Optional[datetime] = Query(
        default=None,
        description="Period end (UTC). Default: latest shared timestamp.",
    ),
    zoom_hours: int = Query(default=48, ge=1, le=168),
):
    latest_pn = crud.get_latest_pn_time(session, SOFIA_BMUS)
    latest_weather = crud.get_latest_weather_time(session)
    if latest_pn is None or latest_weather is None:
        raise HTTPException(404, "Missing generation or weather data")

    latest_shared = min(_as_utc(latest_pn), _as_utc(latest_weather))
    from_utc = _as_utc(from_date)
    to_utc = _as_utc(to_date) if to_date else latest_shared

    if from_utc > to_utc:
        raise HTTPException(400, "from_date must be before or equal to to_date")
    if to_date and to_utc > latest_shared:
        raise HTTPException(
            422,
            f"Requested to_date is too recent. Latest shared timestamp is {latest_shared.isoformat()}",
        )

    generation = crud.get_generation_series(
        session=session,
        bmu_ids=SOFIA_BMUS,
        time_from=from_utc,
        time_to=to_utc,
    )
    wind = crud.get_wind_series(
        session=session,
        time_from=from_utc,
        time_to=to_utc,
    )
    if not generation or not wind:
        raise HTTPException(404, "No overlapping generation/weather data found for requested period")

    full_img = _plot_overlay_base64(
        generation=generation,
        wind=wind,
        title="Sofia Wind Speed and Production",
        end_time=to_utc,
    )
    zoom_img = _plot_overlay_base64(
        generation=generation,
        wind=wind,
        title="Sofia Wind Speed and Production (Zoom)",
        end_time=to_utc,
        zoom_hours=zoom_hours,
    )

    generated_at = html.escape(datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"))
    period_from = html.escape(from_utc.isoformat())
    period_to = html.escape(to_utc.isoformat())
    zoom_hours_html = html.escape(str(zoom_hours))

    html_content = f"""
    <html>
      <head><title>Sofia Wind and Production Report</title></head>
      <body>
        <h1>Sofia Wind Speed and Production</h1>
        <p>Report generated at: {generated_at} UTC</p>
        <p>BMUs: {", ".join(SOFIA_BMUS)}</p>
        <p>Period: {period_from} to {period_to}</p>

        <h2>Full period (overlay)</h2>
        <img alt="Sofia full wind and production overlay" src="data:image/png;base64,{full_img}" />

        <h2>Zoom: last {zoom_hours_html} hours</h2>
        <img alt="Sofia zoom wind and production overlay" src="data:image/png;base64,{zoom_img}" />
      </body>
    </html>
    """
    return HTMLResponse(content=html_content)

@router.get("/b1610", response_class=HTMLResponse, summary="Visualise Sofia B1610 generation (full + 48h zoom)")
def visualise_b1610_generation(
    session: SessionDep,
    from_date: datetime = Query(
        default=BACKFILL_START_DEFAULT,
        description="Period start (UTC). Default: 2026-04-01T00:00:00Z.",
    ),
    to_date: Optional[datetime] = Query(
        default=None,
        description="Period end (UTC). Default: latest available data.",
    ),
    zoom_hours: int = Query(
        default=48,
        ge=1,
        le=168,
        description="Zoom window (hours) at end of series. Default: 48.",
    ),
):
    latest = crud.get_latest_b1610_time(session, SOFIA_BMUS)
    if latest is None:
        raise HTTPException(404, "No Sofia generation data available")

    latest_utc = _as_utc(latest)
    from_utc = _as_utc(from_date)
    to_utc = _as_utc(to_date) if to_date else latest_utc

    if from_utc > to_utc:
        raise HTTPException(400, "from_date must be before or equal to to_date")

    if to_date and to_utc > latest_utc:
        raise HTTPException(
            422,
            f"Requested to_date is too recent. Latest available generation is {latest_utc.isoformat()}",
        )

    generation = crud.get_generation_series_b1610(
        session=session,
        bmu_ids=SOFIA_BMUS,
        time_from=from_utc,
        time_to=to_utc,
    )
    if not generation:
        raise HTTPException(404, "No Sofia generation data found for requested period")

    full_img = _plot_base64(generation, "Sofia Wind Farm Generation (B1610)", end_time=to_utc)
    zoom_img = _plot_base64(
        generation,
        "Sofia Wind Farm Generation (Zoom)",
        end_time=to_utc,
        zoom_hours=zoom_hours,
    )

    generated_at = html.escape(datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"))
    period_from = html.escape(from_utc.isoformat())
    period_to = html.escape(to_utc.isoformat())
    zoom_hours_html = html.escape(str(zoom_hours))

    html_content = f"""
    <html>
      <head><title>Sofia PN Generation Report</title></head>
      <body>
        <h1>Sofia Wind Farm Generation (PN)</h1>
        <p>Report generated at: {generated_at} UTC</p>
        <p>BMUs: {", ".join(SOFIA_BMUS)}</p>
        <p>Period: {period_from} to {period_to}</p>

        <h2>Full period</h2>
        <img alt="Sofia full generation" src="data:image/png;base64,{full_img}" />

        <h2>Zoom: last {zoom_hours_html} hours</h2>
        <img alt="Sofia zoom generation" src="data:image/png;base64,{zoom_img}" />
      </body>
    </html>
    """
    return HTMLResponse(content=html_content)