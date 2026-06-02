"""Fetch weather history + forecast from Open-Meteo."""

from datetime import datetime, timedelta, timezone

import httpx

from app.utils import (
    BACKFILL_START_DEFAULT,
    WEATHER_API_BASE,
    WEATHER_LATITUDE,
    WEATHER_LONGITUDE,
    WEATHER_FORECAST_DAYS,
)


def _parse_openmeteo_hourly(payload: dict) -> list[dict]:
    hourly = payload.get("hourly", {})
    times = hourly.get("time", [])
    wind_120 = hourly.get("wind_speed_120m", [])
    wind_180 = hourly.get("wind_speed_180m", [])

    size = min(len(times), len(wind_120), len(wind_180))
    records: list[dict] = []
    for idx in range(size):
        if times[idx] is None or wind_120[idx] is None or wind_180[idx] is None:
            continue
        time_from = datetime.fromisoformat(times[idx]).replace(tzinfo=timezone.utc)
        records.append(
            {
                "time_from": time_from,
                "time_to": time_from + timedelta(hours=1),
                "wind_speed_120m": float(wind_120[idx]),
                "wind_speed_180m": float(wind_180[idx]),
                "source": "weather",
            }
        )
    return records


async def fetch_weather_backfill(
    client: httpx.AsyncClient,
    dateTo: datetime,
    dateFrom: datetime = BACKFILL_START_DEFAULT,
    forecast_days: int = WEATHER_FORECAST_DAYS,
) -> list[dict]:
    end_with_forecast = dateTo.astimezone(timezone.utc) + timedelta(days=forecast_days)
    params = {
        "latitude": WEATHER_LATITUDE,
        "longitude": WEATHER_LONGITUDE,
        "hourly": ["wind_speed_120m", "wind_speed_180m"],
        "wind_speed_unit": "kmh",
        "start_date": dateFrom.astimezone(timezone.utc).date().isoformat(),
        "end_date": end_with_forecast.date().isoformat(),
        "timezone": "UTC",
    }
    response = await client.get(WEATHER_API_BASE, params=params, timeout=45.0)
    response.raise_for_status()
    return _parse_openmeteo_hourly(response.json())
