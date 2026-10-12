"""Fetch weather history + forecast from Open-Meteo.

Vent à 120 m partout, en km/h, heures en GMT (UTC) :
- historique : API « historical forecast » (mêmes modèles et mêmes variables
  que la prévision, archivés). L'API « archive » ne propose que 10 m et 100 m,
  ce qui mélangeait deux hauteurs dans la table ;
- tâche horaire : prévision à 3 jours + 7 jours passés.

https://historical-forecast-api.open-meteo.com/v1/forecast?latitude=55.21&longitude=2.33&start_date=2026-04-01&end_date=2026-06-04&hourly=wind_speed_120m&timezone=GMT
https://api.open-meteo.com/v1/forecast?latitude=55.21&longitude=2.33&hourly=wind_speed_120m&past_days=7&forecast_days=3&timezone=GMT
"""
import logging
from datetime import datetime, timezone

import httpx

from app.utils import BACKFILL_START_DEFAULT

WEATHER_API_FORECAST = "https://api.open-meteo.com/v1/forecast"
WEATHER_API_HISTORY = "https://historical-forecast-api.open-meteo.com/v1/forecast"
WEATHER_LATITUDE = 55.21
WEATHER_LONGITUDE = 2.33
WEATHER_FORECAST_DAYS = 3
WEATHER_VARIABLE = "wind_speed_120m"

logger = logging.getLogger(__name__)

def _parse_openmeteo_hourly(payload: dict) -> list[dict]:
    if payload.get("timezone") != "GMT":
        raise ValueError(f"Open-Meteo times are not GMT: {payload.get('timezone')}")
    hourly = payload["hourly"]

    times = hourly["time"]
    wind_120m = hourly.get(WEATHER_VARIABLE, [])

    records = []
    missing = 0

    for time_str, wind in zip(times, wind_120m):
        if wind is None:
            missing += 1
            continue
        records.append(
            {
                "time_from": datetime.fromisoformat(time_str).replace(tzinfo=timezone.utc),
                "wind_speed": float(wind),
            }
        )

    if missing:
        logger.info("[weather] %d heures sans valeur ignorées", missing)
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
        "hourly": WEATHER_VARIABLE,
        "timezone": "GMT",
    }

    response = await client.get(
        WEATHER_API_HISTORY,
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
        "hourly": WEATHER_VARIABLE,
        "forecast_days": forecast_days,
        "past_days": 7,
        "timezone": "GMT",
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
        plt.ylabel("Wind speed 120 m (km/h)")
        plt.grid(True)

        plt.tight_layout()
        plt.show()

    asyncio.run(main())