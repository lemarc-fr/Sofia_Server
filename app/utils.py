from __future__ import annotations

from datetime import datetime, timezone
import zoneinfo
from typing import Literal

BACKFILL_START_DEFAULT = datetime(2026, 4, 1, tzinfo=timezone.utc)
INSIGHTS_BASE = "https://data.elexon.co.uk/bmrs/api/v1"
WEATHER_API_FORECAST = "https://api.open-meteo.com/v1/forecast"
WEATHER_API_ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
WEATHER_LATITUDE = 55.21
WEATHER_LONGITUDE = 2.33
WEATHER_FORECAST_DAYS = 7

BMU_IDS: list[str] = [
    "T_SOFOW-11",
    "T_SOFOW-12",
    "T_SOFOW-21",
    "T_SOFOW-22",
    "T_HEYM11",
]

BmuId = Literal[
    "T_SOFOW-11",
    "T_SOFOW-12",
    "T_SOFOW-21",
    "T_SOFOW-22",
    "T_HEYM11",
]

_UK_TZ = zoneinfo.ZoneInfo("Europe/London")
DB_PATH = "sofia.db"
