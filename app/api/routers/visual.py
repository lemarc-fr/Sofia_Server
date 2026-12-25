import base64
import html
import io
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse

from app.api.deps import SessionDep
from app.db import crud
from app.utils import BACKFILL_START_DEFAULT, SOFIA_BMUS

router = APIRouter(prefix="/visual", tags=["Visualisation"])


def _pyplot():
    """matplotlib, chargé au premier graphique : son import ralentirait chaque démarrage à froid."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    return plt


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

    plt = _pyplot()
    plt.figure(figsize=(10, 5))
    plt.plot(times, values, label="Generation (MW)")

    if zoom_hours is not None:
        plt.xlim(start_zoom, end_time)
        plt.title(f"{title} - Last {zoom_hours} Hours")
    else:
        plt.title(title)

    plt.xlabel("Time (UTC)")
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

    plt = _pyplot()
    plt.figure(figsize=(10, 5))

    ax1 = plt.gca()
    ax2 = ax1.twinx()

    ax1.plot(g_times, g_values, label="Generation (MW)", color="tab:blue")
    ax2.plot(w_times, w_values, label="Wind speed 120m (km/h)", color="tab:orange")

    ax1.set_xlabel("Time (UTC)")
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
        <p>Report generated at: {generated_at} UTC (all times UTC)</p>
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
        <p>Report generated at: {generated_at} UTC (all times UTC)</p>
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
    # B1610 = MWh par demi-heure : x2 pour des MW moyens, comparables au PN
    generation = [{"time_from": row["time_from"], "total_mw": row["quantity"] * 2} for row in generation]

    full_img = _plot_base64(generation, "Sofia Wind Farm Generation (B1610)", end_time=to_utc)
    zoom_img = _plot_base64(
        generation,
        "Sofia Wind Farm Generation (B1610, zoom)",
        end_time=to_utc,
        zoom_hours=zoom_hours,
    )

    generated_at = html.escape(datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"))
    period_from = html.escape(from_utc.isoformat())
    period_to = html.escape(to_utc.isoformat())
    zoom_hours_html = html.escape(str(zoom_hours))

    html_content = f"""
    <html>
      <head><title>Sofia B1610 Generation Report</title></head>
      <body>
        <h1>Sofia Wind Farm Generation (B1610, MW = MWh per half-hour x 2)</h1>
        <p>Report generated at: {generated_at} UTC (all times UTC)</p>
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

def _completeness_heatmap_base64(daily: dict) -> str:
    import numpy as np
    from matplotlib.colors import ListedColormap

    days = daily["days"]
    rows = daily["rows"]
    matrix = np.array(
        [[np.nan if v is None else v for v in row["completeness"]] for row in rows],
        dtype=float,
    )
    labels = [f"{row['dataset']} {row['bmu_id'] or ''}".strip() for row in rows]

    plt = _pyplot()
    cmap = ListedColormap(plt.get_cmap("RdYlGn")(np.linspace(0, 1, 256)))
    cmap.set_bad("#d9d9d9")

    fig, ax = plt.subplots(figsize=(14, 0.35 * len(rows) + 1.6))
    image = ax.imshow(matrix, aspect="auto", cmap=cmap, vmin=0, vmax=1, interpolation="nearest")
    ax.set_yticks(range(len(labels)), labels)
    step = max(1, len(days) // 20)
    ax.set_xticks(range(0, len(days), step), [days[i].strftime("%d/%m") for i in range(0, len(days), step)])
    ax.set_xlabel("Settlement day (Europe/London) - grey: before the first or after the latest data point")
    fig.colorbar(image, ax=ax, fraction=0.02, pad=0.01, label="share of periods present")
    fig.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return base64.b64encode(buf.read()).decode("utf-8")


def _fmt(value) -> str:
    if value is None:
        return "-"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    return html.escape(str(value))


def _table(headers: list[str], rows: list[list], empty: str) -> str:
    if not rows:
        return f"<p class='ok'>{html.escape(empty)}</p>"
    head = "".join(f"<th>{html.escape(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


@router.get(
    "/quality",
    response_class=HTMLResponse,
    summary="Data quality: coverage, gaps, delays and anomalies",
)
def visualise_quality(session: SessionDep):
    from app.quality import build_report

    report = build_report(session)
    limits = report["thresholds"]

    series_rows = []
    for s in report["series"]:
        state = "<span class='ok'>OK</span>" if s["lag_ok"] and not s["missing"] else "<span class='ko'>check</span>"
        series_rows.append([
            _fmt(s["dataset"]), _fmt(s["bmu_id"]), _fmt(s["first"]), _fmt(s["last"]),
            _fmt(s["rows"]), _fmt(s["expected"]),
            f"<span class='{'ko' if s['missing'] else 'ok'}'>{s['missing']}</span>",
            f"<span class='{'ok' if s['lag_ok'] else 'ko'}'>{_fmt(s['lag_hours'])} h</span>"
            f" <small>(max {s['lag_limit_hours']:g} h)</small>",
            state,
        ])

    gap_rows = [
        [_fmt(g["dataset"]), _fmt(g["bmu_id"]), _fmt(g["start"]), _fmt(g["end"]), _fmt(g["periods"])]
        for g in report["gaps"]
    ]
    anomaly_rows = [
        [_fmt(a["dataset"]), _fmt(a["bmu_id"]), _fmt(a["label"]), _fmt(a["start"]), _fmt(a["end"]),
         _fmt(a["periods"] or ""), _fmt(a["detail"])]
        for a in report["anomalies"]
    ]
    heatmap = _completeness_heatmap_base64(report["daily"])
    generated_at = _fmt(report["generated_at"])

    html_content = f"""
    <html>
      <head>
        <title>Sofia Data Quality</title>
        <style>
          body {{ font-family: sans-serif; margin: 24px; color: #222; }}
          table {{ border-collapse: collapse; margin-bottom: 8px; font-size: 13px; }}
          th, td {{ border: 1px solid #ccc; padding: 3px 8px; text-align: left; }}
          th {{ background: #f0f0f0; }}
          .ok {{ color: #2e7d32; }}
          .ko {{ color: #c62828; font-weight: bold; }}
          small {{ color: #777; }}
          img {{ max-width: 100%; }}
        </style>
      </head>
      <body>
        <h1>Sofia data quality</h1>
        <p>Generated at {generated_at} UTC. All times are UTC; a period ends where the next one starts.
           B1610 is published about 6-7 days late, PN about 1 hour ahead, weather includes a 3-day forecast.
           JSON version: <a href="/quality">/quality</a>.</p>

        <h2>Coverage</h2>
        {_table(["Dataset", "BMU", "First", "Latest", "Rows", "Expected", "Missing", "Delay", "State"],
                series_rows, "No data.")}

        <h2>Completeness per day</h2>
        <img alt="Completeness per settlement day" src="data:image/png;base64,{heatmap}" />

        <h2>Gaps ({len(gap_rows)})</h2>
        {_table(["Dataset", "BMU", "From", "To", "Missing periods"], gap_rows, "No gap.")}

        <h2>Anomalies ({len(anomaly_rows)})</h2>
        <p><small>Thresholds: above {limits["capacity_tolerance"] * 100:.0f} % of the unit capacity
           (REMIT normal capacity), B1610 import below {limits["import_limit_mw"]:.0f} MW,
           PN and B1610 more than {limits["pn_b1610_gap_mw"]:.0f} MW apart (B1610 converted to MW),
           REMIT notices still Active after their end or with normal != available + unavailable.
           Consecutive periods with the same problem are grouped.</small></p>
        {_table(["Dataset", "BMU", "Problem", "From", "To", "Periods", "Detail"], anomaly_rows, "No anomaly.")}
      </body>
    </html>
    """
    return HTMLResponse(content=html_content)
