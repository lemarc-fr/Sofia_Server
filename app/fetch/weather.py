"""Fetch weather history + forecast from Open-Meteo."""

from datetime import datetime, timedelta, timezone

import httpx

from app.utils import (
    BACKFILL_START_DEFAULT,
    WEATHER_LATITUDE,
    WEATHER_LONGITUDE,
    WEATHER_FORECAST_DAYS, WEATHER_API_ARCHIVE, WEATHER_API_FORECAST,
)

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
            slots = await fetch_weather_backfill(client, date)
            slots += await fetch_weather_forecast(client)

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