"""Fetch weather history + forecast from Open-Meteo."""
"""
https://archive-api.open-meteo.com/v1/archive?latitude=52.52&longitude=13.41&start_date=2026-04-01&end_date=2026-06-04&hourly=wind_speed_100m
https://api.open-meteo.com/v1/forecast?latitude=55.21&longitude=2.33&hourly=wind_speed_120m&past_days=7&forecast_days=3
"""
from datetime import datetime, timedelta, timezone

import httpx

from app.utils import BACKFILL_START_DEFAULT

WEATHER_API_FORECAST = "https://api.open-meteo.com/v1/forecast"
WEATHER_API_ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
WEATHER_LATITUDE = 55.21
WEATHER_LONGITUDE = 2.33
WEATHER_FORECAST_DAYS = 3

def _parse_openmeteo_hourly(payload: dict) -> list[dict]:
    hourly = payload["hourly"]

    times = hourly["time"]
    wind_120m = hourly.get("wind_speed_120m", hourly.get("wind_speed_100m", []))

    records = []

    for i, time_str in enumerate(times):
        start = datetime.fromisoformat(time_str).replace(tzinfo=timezone.utc)

        records.append(
            {
                "time_from": start,
                "time_to": start + timedelta(hours=1),
                "wind_speed": (
                    float(wind_120m[i]) if i < len(wind_120m) else None
                ),
                "source": "weather",
            }
        )

    return records


async def fetch_weather_backfill(
    client: httpx.AsyncClient,
    dateTo: datetime,
    dateFrom: datetime = BACKFILL_START_DEFAULT,
) -> list[dict]:
    params = {
        "latitude": WEATHER_LATITUDE,
        "longitude": WEATHER_LONGITUDE,
        "start_date": dateFrom.date().isoformat(),
        "end_date": dateTo.date().isoformat(),
        "hourly": "wind_speed_100m,",
    }

    response = await client.get(
        WEATHER_API_ARCHIVE,
        params=params,
    )
    response.raise_for_status()

    return _parse_openmeteo_hourly(response.json())


async def fetch_weather_forecast(
    client: httpx.AsyncClient,
    forecast_days: int = WEATHER_FORECAST_DAYS,
) -> list[dict]:
    params = {
        "latitude": WEATHER_LATITUDE,
        "longitude": WEATHER_LONGITUDE,
        "hourly": "wind_speed_120m",
        "forecast_days": forecast_days,
        "past_days": 7
    }

    response = await client.get(
        WEATHER_API_FORECAST,
        params=params,
    )
    response.raise_for_status()

    return _parse_openmeteo_hourly(response.json())


if __name__ == "__main__":
    import asyncio
    import matplotlib

    matplotlib.use("TkAgg")
    import matplotlib.pyplot as plt

    async def main():
        date = datetime(
            2026,
            6,
            3,
            tzinfo=timezone.utc,
        )

        async with httpx.AsyncClient() as client:
            try :
                back = await fetch_weather_backfill(client, date)
            except httpx.HTTPStatusError as exc:
                print(f"Error fetching backfill: {exc}")
                back = []
            try :
                a = await fetch_weather_forecast(client)
            except httpx.HTTPStatusError as exc:
                print(f"Error fetching forecast: {exc}")
                a = []

        slots = back + a

        times = [slot["time_from"] for slot in slots]
        winds = [slot["wind_speed"] for slot in slots]

        plt.figure(figsize=(12, 6))
        plt.plot(times, winds)
        plt.title("Wind speed")
        plt.xlabel("Date")
        plt.ylabel("Wind speed (m/s)")
        plt.grid(True)

        plt.tight_layout()
        plt.show()

    asyncio.run(main())