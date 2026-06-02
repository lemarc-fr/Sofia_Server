from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Query

from app.api.deps import SessionDep
from app.db import crud
from app.db.schemas import WeatherDateRange, WeatherLatestTimestamp, WeatherResponse
from app.scheduler import refresh_weather
from app.utils import BACKFILL_START_DEFAULT

router = APIRouter(prefix="/weather", tags=["Weather"])


@router.get("/date-range", response_model=WeatherDateRange)
def weather_date_range(session: SessionDep):
    return crud.get_weather_date_range(session)


@router.get("/latest", response_model=WeatherLatestTimestamp)
def weather_latest(session: SessionDep):
    return crud.get_latest_weather_timestamp(session)


@router.post("/refresh")
async def force_refresh_weather(
    date_from: Optional[datetime] = Query(default=None),
    date_to: Optional[datetime] = Query(default=None),
):
    saved = await refresh_weather(
        date_from=date_from or BACKFILL_START_DEFAULT,
        date_to=date_to,
    )
    return {"saved": saved}


@router.get("", response_model=list[WeatherResponse])
def get_weather(
    session: SessionDep,
    time_from: datetime = Query(...),
    time_to: datetime = Query(...),
):
    return crud.get_weather_records(session, time_from, time_to)
